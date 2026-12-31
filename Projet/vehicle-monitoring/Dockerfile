# Image du projet : interface web, analyse YOLO et suivi MLflow (CPU).
# Construire et lancer : docker compose up --build
FROM python:3.12-slim

# bibliothèques système demandées par OpenCV
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# les bibliothèques AVANT le code : cette étape lente reste en cache
RUN pip install --no-cache-dir torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cpu
COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt

COPY . .
# vidéo de démonstration (Intel sample-videos, CC BY 4.0), absente de Git
ADD https://github.com/intel-iot-devkit/sample-videos/raw/master/car-detection.mp4 videos/input/car-detection.mp4

EXPOSE 8501
CMD ["python", "-m", "streamlit", "run", "ui/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]
