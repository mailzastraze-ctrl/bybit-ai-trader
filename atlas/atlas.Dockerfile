# Bybit Atlas 2.2 – headless server (Railway service «atlas», research only, never trades).
# Built from the repository root: RAILWAY_DOCKERFILE_PATH=atlas/atlas.Dockerfile, watch pattern atlas/**.
FROM golang:1.24-alpine AS build
WORKDIR /src
COPY atlas/ ./
RUN CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o /atlas .

FROM alpine:3.20
RUN apk add --no-cache ca-certificates tzdata
COPY --from=build /atlas /usr/local/bin/atlas
ENV ATLAS_WORKERS=2 PORT=8080
EXPOSE 8080
CMD ["atlas", "-server", "-cache", "/data/atlas"]
