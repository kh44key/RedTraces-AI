# Reuse the already verified local collector image. This avoids another pull of
# the Python base layer on this device while retaining the same Python 3.12
# runtime used by the existing Telegram service.
ARG REDTRACES_CORE_BASE=redtraces-ai-telegram:latest
FROM ${REDTRACES_CORE_BASE}

ARG INSTALL_CORE_REQUIREMENTS=1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# This is the supplied project's Telegram/API runtime. The full requirements
# remain with its retained source for optional offline rule-generation tools.
COPY docker/redtraces-core-requirements.txt /tmp/requirements.txt
RUN if [ "$INSTALL_CORE_REQUIREMENTS" = "1" ]; then \
      pip install --no-cache-dir --retries 10 --timeout 180 -r /tmp/requirements.txt; \
    else \
      pip install --no-cache-dir 'pwdlib[argon2]>=0.2,<1'; \
    fi

ARG WITH_SIGMA=0
RUN if [ "$WITH_SIGMA" = "1" ]; then pip install --no-cache-dir 'stix2>=3,<4' 'pysigma==2.5.0' 'pysigma-backend-elasticsearch==2.3.0' 'pysigma-backend-splunk==3.3.0'; fi
RUN if [ "$WITH_SIGMA" = "1" ]; then pip install --only-binary=:all: --no-cache-dir 'yara-python>=4.5,<5'; fi
ARG WITH_SECUREBERT=0
RUN if [ "$WITH_SECUREBERT" = "1" ]; then pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch==2.8.0+cpu' && pip install --no-cache-dir 'transformers==4.57.6' 'safetensors==0.8.0' && pip check; fi
COPY redtraces-core/ /app/
COPY docker/redtraces_telegram_runner.py /app/redtraces_telegram_runner.py
