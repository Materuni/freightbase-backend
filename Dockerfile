FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc curl \
    libcairo2 libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf-2.0-0 libffi-dev shared-mime-info libglib2.0-0 fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements/ /app/requirements/
RUN pip install --no-cache-dir -r requirements/production.txt
COPY . /app/
RUN chmod +x /app/entrypoint.sh
EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
# --timeout 180: registration provisions the tenant schema synchronously
# (full tenant migration sequence against remote Postgres). Under the 30s
# default, the worker gets SIGKILL'd mid-registration, leaving a half-created
# tenant: schema exists, but no Domain/admin/Membership (observed live
# 2026-08-24 with the doctor/jojo tenants, and the same failure produced the
# five Roberson ghosts on kezmak-real-estate). Same fix as that repo's
# Dockerfile; the real cure (async provisioning via a worker) is backlog.
CMD ["gunicorn", "freightbase.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "180"]
