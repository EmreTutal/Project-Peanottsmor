# T13 deployment target: Hugging Face Spaces, Docker SDK, free CPU Basic hardware.
# See docs/deployment_decisions.md (T13-D001-D003) and analysis/tickets/TICKET-T13-deployment.md.
FROM python:3.12-slim

# HF Spaces Docker containers run as UID 1000; creating that user (and owning
# every copied file) avoids the permission errors HF's own docs warn about.
# https://huggingface.co/docs/hub/en/spaces-sdks-docker
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH

WORKDIR $HOME/app

COPY --chown=user . .

RUN pip install --no-cache-dir --user -e ".[web,orchestration,ui]"

# HF Spaces routes external traffic to this port by default (declared again
# as `app_port: 7860` in the project README's Space YAML front matter).
EXPOSE 7860

# .env is optional and read only if present (src/peanottsmor/config/settings.py);
# real secrets come from the platform's own environment, never from the image.
CMD ["streamlit", "run", "src/peanottsmor/ui/app.py", \
     "--server.address=0.0.0.0", "--server.port=7860", "--server.headless=true"]
