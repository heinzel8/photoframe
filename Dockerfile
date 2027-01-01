FROM python:3.13-slim
RUN pip install --no-cache-dir pillow
WORKDIR /app
COPY server.py index.html ./
COPY static ./static
ENV PHOTOFRAME_PHOTOS=/photos \
    PHOTOFRAME_CACHE=/cache \
    PHOTOFRAME_PORT=8080 \
    PYTHONUNBUFFERED=1
EXPOSE 8080
VOLUME ["/cache"]
USER 99:100
CMD ["python3", "server.py"]
