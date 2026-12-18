FROM python:3.13-slim
WORKDIR /floor
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY costs.py app.py chart.py engine.py feeds.py dashboard.html settings.json ./
CMD ["python","-u","app.py","--market","--watch"]
