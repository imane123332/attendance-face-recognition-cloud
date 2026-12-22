FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/models/hf

# psycopg2-binary / opencv-python-headless sont des wheels precompiles : pas besoin de gcc/libpq/libgl

COPY requirements.txt requirements-deepface.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Moteur legacy DeepFace/Facenet (TensorFlow, ~2 Go) : docker build --build-arg WITH_DEEPFACE=true
ARG WITH_DEEPFACE=false
RUN if [ "$WITH_DEEPFACE" = "true" ]; then pip install --no-cache-dir -r requirements-deepface.txt; fi

COPY app ./app

# Telecharge les modeles Hugging Face pendant le build : l'image fonctionne ensuite sans
# acces a huggingface.co (VM DevStack sans Internet). PRELOAD_MODELS=false pour les telecharger au demarrage.
ARG PRELOAD_MODELS=true
RUN if [ "$PRELOAD_MODELS" = "true" ]; then python -m app.face_engine; fi

EXPOSE 8003
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003"]
