FROM python:3.13-alpine
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=5008 DATA_DIR=/app/data
RUN addgroup -S door && adduser -S -G door door && mkdir -p /app/data && chown door:door /app/data
COPY app.py .
COPY static ./static
USER door
EXPOSE 5008
CMD ["python", "app.py"]
