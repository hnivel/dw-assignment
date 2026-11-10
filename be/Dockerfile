FROM python:3.12-slim
WORKDIR /srv
COPY be/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY dw-schema-ddl.sql dss-app-schema.sql /srv/schema/
COPY sources /srv/schema/sources
COPY be/app /srv/app
COPY be/tests /srv/tests
ENV SCHEMA_DIR=/srv/schema
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
