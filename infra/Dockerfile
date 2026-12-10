FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    latexmk \
    texlive-latex-base \
    texlive-latex-recommended \
    texlive-latex-extra \
    texlive-publishers \
    texlive-science \
    texlive-bibtex-extra \
    texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*

COPY hub/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY hub ./hub
COPY kaggle ./kaggle

RUN mkdir -p /data/files

EXPOSE 8000

CMD ["uvicorn", "hub.main:app", "--host", "0.0.0.0", "--port", "8000"]
