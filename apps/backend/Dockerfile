FROM rust:1.83-slim-bookworm AS rust-engine-build
WORKDIR /src
COPY engines/rust-core/Cargo.toml ./
COPY engines/rust-core/src ./src
RUN cargo test --release && cargo build --release


FROM gcc:14-bookworm AS cpp-engine-build
WORKDIR /src
COPY engines/cpp-native/include ./include
COPY engines/cpp-native/src ./src
RUN g++ -std=c++20 -O3 -fPIC -shared -Wall -Wextra -Wpedantic -Werror \
    -Iinclude src/ithute_cpp_native.cpp -o /libithute_cpp_native.so

WORKDIR /cluster
COPY engines/cpp-cluster/include ./include
COPY engines/cpp-cluster/src ./src
RUN g++ -std=c++20 -O3 -fPIC -shared -Wall -Wextra -Wpedantic -Werror \
    -Iinclude src/cluster_graph.cpp src/placement_scheduler.cpp src/c_api.cpp -o /libithute_cpp_cluster.so


FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10 \
    ITHUTE_RUST_CORE_LIBRARY=/opt/ithute-engines/libithute_rust_core.so \
    ITHUTE_CPP_NATIVE_LIBRARY=/opt/ithute-engines/libithute_cpp_native.so \
    ITHUTE_CPP_CLUSTER_LIBRARY=/opt/ithute-engines/libithute_cpp_cluster.so

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates libcairo2 libgdk-pixbuf-2.0-0 fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

COPY apps/backend/requirements.txt .
RUN set -eux; \
    for attempt in 1 2 3; do \
        pip install --no-cache-dir --timeout 120 --retries 10 -r requirements.txt && break; \
        if [ "$attempt" -eq 3 ]; then \
            echo "pip install failed after 3 attempts" >&2; \
            exit 1; \
        fi; \
        echo "pip install failed (attempt ${attempt}/3); retrying in 10 seconds..." >&2; \
        sleep 10; \
    done

RUN mkdir -p /opt/ithute-engines
COPY --from=rust-engine-build /src/target/release/libithute_rust_core.so /opt/ithute-engines/libithute_rust_core.so
COPY --from=cpp-engine-build /libithute_cpp_native.so /opt/ithute-engines/libithute_cpp_native.so
COPY --from=cpp-engine-build /libithute_cpp_cluster.so /opt/ithute-engines/libithute_cpp_cluster.so
COPY products/business_documents/engine/src/ithute_document_engine/ ./ithute_document_engine/
COPY products/imail/backend/src/ithute_imail/ ./ithute_imail/
COPY shared/backend/src/ithute_shared/ ./ithute_shared/
COPY products/hardware/backend/src/ithute_hardware/ ./ithute_hardware/
COPY products/developer/backend/src/ithute_developer/ ./ithute_developer/
COPY products/customer_operations/backend/src/ithute_customer_operations/ ./ithute_customer_operations/
COPY products/operations/backend/src/ithute_operations/ ./ithute_operations/
COPY products/mail_operations/backend/src/ithute_mail_operations/ ./ithute_mail_operations/
COPY products/domains/backend/src/ithute_domains/ ./ithute_domains/
COPY products/hosting/backend/src/ithute_hosting/ ./ithute_hosting/
COPY products/billing/backend/src/ithute_billing/ ./ithute_billing/
COPY products/security/backend/src/ithute_security/ ./ithute_security/
COPY products/identity/backend/src/ithute_identity/ ./ithute_identity/
COPY products/office/backend/src/ithute_office/ ./ithute_office/
COPY apps/backend/ .

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
