FROM golang:1.27-alpine AS pb
RUN CGO_ENABLED=0 GOBIN=/out go install github.com/pocketbase/pocketbase/examples/base@v0.40.6

FROM alpine:3.22
RUN apk add --no-cache ca-certificates
COPY --from=pb /out/base /pocketbase
COPY pb_migrations /pb_migrations
EXPOSE 8080
CMD ["sh", "-c", "exec /pocketbase serve --dev=false --http=0.0.0.0:${PORT:-8080} --dir=/pb_data --migrationsDir=/pb_migrations"]
