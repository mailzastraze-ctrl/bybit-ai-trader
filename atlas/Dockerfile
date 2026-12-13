# Bybit Atlas 2.2 – headless server (Railway service «atlas», research only, never trades).
# The service builds with root directory /atlas (this folder is the build context) and watches /atlas/**.
FROM golang:1.24-alpine AS build
WORKDIR /src
COPY . ./
RUN CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o /atlas .

FROM alpine:3.20
RUN apk add --no-cache ca-certificates tzdata
COPY --from=build /atlas /usr/local/bin/atlas
ENV ATLAS_WORKERS=2 PORT=8080
EXPOSE 8080
CMD ["atlas", "-server", "-cache", "/data/atlas"]
