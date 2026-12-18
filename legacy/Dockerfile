FROM perl:5.38-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq-dev gcc make libc6-dev \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY cpanfile ./
RUN cpanm --notest --installdeps . && rm -rf ~/.cpanm
COPY lib ./lib
COPY bin ./bin
COPY app.pl ./
EXPOSE 3000
HEALTHCHECK --interval=3s --timeout=2s --retries=20 \
    CMD perl -MIO::Socket::INET -e 'exit !IO::Socket::INET->new("127.0.0.1:3000")'
# prefork: several worker processes, like the production setup
CMD ["perl", "app.pl", "prefork", "-l", "http://*:3000", "-w", "4"]
