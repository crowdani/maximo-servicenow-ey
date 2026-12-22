# Resilient Railway demo apps. Build context is staged by deploy/deploy.sh (apps/ plus the two geometry files only).
FROM image-registry.openshift-image-registry.svc:5000/openshift/python:3.12-ubi9
USER 0
WORKDIR /opt/rr
RUN pip install --no-cache-dir requests==2.31.0
COPY apps/ /opt/rr/apps/
COPY demo-data/ /opt/rr/demo-data/
RUN chmod -R g=u /opt/rr && find /opt/rr -name __pycache__ -prune -exec rm -rf {} +
USER 1001
ENV RR_HOST=0.0.0.0 RR_PORT=8780 PYTHONUNBUFFERED=1
EXPOSE 8780
CMD ["python3", "/opt/rr/apps/server.py"]
