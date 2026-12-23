FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1

# Libraries come first, so a code change does not download them again.
COPY pyproject.toml ./
COPY app/__init__.py ./app/
RUN pip install --no-cache-dir . && useradd --system app

COPY app ./app
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
