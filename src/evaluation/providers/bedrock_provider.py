from eval.runner import MAX_TOKENS
from .base import Hosted, Reply, Unavailable


class BedrockVision(Hosted):
    name = "bedrock"
    model_id = "amazon.nova-2-lite-v1:0"
    version = "v1:0"
    method = "cloud-hosted"

    def get_model_metadata(self):
        return dict(
            **super().get_model_metadata(),
            region=getattr(self, "region", None),
            invocation_model_id=getattr(self, "target", None)
        )

    def validate_configuration(self):
        import boto3
        from botocore.config import Config

        session = boto3.Session()
        self.region = session.region_name
        if not session.region_name or not session.get_credentials():
            raise Unavailable("Bedrock requires a region and an AWS identity")
        config = Config(retries={"total_max_attempts": 1}, read_timeout=90)
        catalog = session.client("bedrock", config=config)
        self.details = catalog.get_foundation_model(modelIdentifier=self.model_id)[
            "modelDetails"
        ]
        access = catalog.get_foundation_model_availability(modelId=self.model_id)
        if (
            access.get("regionAvailability") != "AVAILABLE"
            or access.get("authorizationStatus") != "AUTHORIZED"
            or access.get("entitlementAvailability") != "AVAILABLE"
            or access.get("agreementAvailability", {}).get("status") != "AVAILABLE"
        ):
            raise Unavailable("Regional model access is unconfirmed")
        self.target = self.model_id
        if "ON_DEMAND" not in self.details["inferenceTypesSupported"]:
            profiles = catalog.get_paginator("list_inference_profiles")
            for page in profiles.paginate(typeEquals="SYSTEM_DEFINED"):
                for profile in page["inferenceProfileSummaries"]:
                    targets = profile.get("models", [])
                    if (
                        profile["status"] == "ACTIVE"
                        and targets
                        and all(
                            m["modelArn"].endswith("/" + self.model_id) for m in targets
                        )
                    ):
                        self.target = profile["inferenceProfileId"]
                        break
                if self.target != self.model_id:
                    break
            else:
                raise Unavailable("No regional inference profile for Nova 2 Lite")
        self.client = session.client("bedrock-runtime", config=config)

    def validate_image_support(self):
        if "IMAGE" not in self.details["inputModalities"]:
            raise Unavailable("Regional model catalog lacks IMAGE capability")

    def request(self, image, question):
        response = self.client.converse(
            modelId=self.target,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"image": {"format": "png", "source": {"bytes": image}}},
                        {"text": question},
                    ],
                }
            ],
            inferenceConfig={"maxTokens": MAX_TOKENS, "temperature": 0},
        )
        content = response["output"]["message"]["content"]
        usage = response.get("usage", {})
        return Reply(
            "".join(b.get("text", "") for b in content),
            usage.get("inputTokens"),
            usage.get("outputTokens"),
            response["stopReason"] == "max_tokens",
        )
