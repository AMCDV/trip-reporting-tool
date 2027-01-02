# The full image name lets Podman find it without a registry search list.
FROM docker.io/library/python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install the packages first, so a code change does not install them again.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# The app user can write only to these two folders. New volumes copy this owner.
RUN useradd --system --uid 10001 --no-create-home app \
    && mkdir -p data backups \
    && chown app:app data backups
USER app

EXPOSE 8080

# Run one process only. The count of wrong passwords is in memory (see auth.py).
CMD ["waitress-serve", "--port=8080", "--call", "app:create_app"]
