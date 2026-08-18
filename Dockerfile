FROM python:3.11-slim

ARG INSTALL_ARGOS=false

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TTS_HOST=0.0.0.0 \
    TTS_PORT=7860

WORKDIR /app

COPY requirements.txt requirements-offline-translate.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt \
    && if [ "$INSTALL_ARGOS" = "true" ]; then pip install --no-cache-dir -r requirements-offline-translate.txt; fi

COPY app.py setup_offline_translation.py ./
RUN mkdir -p /app/outputs \
    && if [ "$INSTALL_ARGOS" = "true" ]; then python setup_offline_translation.py; fi

EXPOSE 7860

CMD ["python", "app.py"]
