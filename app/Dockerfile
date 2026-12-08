# Live prototype (Hugging Face Space): the web app over the real pipeline.
# The root Dockerfile is the judges' CLI (reproduce / fresh); this one serves app/server.py on port 7860.
FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python -c "from app.server import build_reviews; build_reviews()" && chmod -R a+rwX /app/tasks
ENV PYTHONUNBUFFERED=1 PACKSENSE_CACHE=/tmp/packsense-app PORT=7860
EXPOSE 7860
CMD ["python", "app/server.py"]
