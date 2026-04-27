# elk-stack-demo

Local ELK stack (Elasticsearch + Logstash + Kibana) running with Docker Compose, fed by a Python script that emits fake API logs as JSON. Learning exercise to understand log aggregation and observability.

The point of this repo is **not** to build a production observability platform, but to walk through every concept involved in a log aggregation pipeline: ingestion, parsing, indexing, querying, visualization. every concept involved in a log aggregation pipeline: ingestion, parsing, indexing, querying, visualization.

---

## Demo

The full stack running locally:

![Stack running](screenshots/docker-compose-ps.png)

Filtering server errors in Kibana Discover (`status_code: 500`):

![Kibana Discover with filter](screenshots/kibana-discover-500.png)

The 3 errors out of 200 logs match the ~2% rate configured in `generate_logs.py`.


---
## 1. Run it

Requires Docker (Docker Desktop on Mac/Windows, native engine on Linux). The Python part has zero external dependencies — only the standard library — so no venv needed strictly speaking.

```bash
# 1. Start the stack (~1-2 min on first run, images are heavy)
docker compose up -d

# 2. Check everything is up
docker compose ps

# 3. Generate logs
python generate_logs.py --n 200 --delay 0.05

# 4. Open Kibana
# -> http://localhost:5601
```

If you use [uv](https://docs.astral.sh/uv/) like I do, step 3 can also be:

```bash
uv run python generate_logs.py --n 200 --delay 0.05
```

`uv run` executes a Python script in a managed environment without you having to activate a venv — convenient even for stdlib-only scripts.

In Kibana:
1. *Stack Management → Data Views → Create data view*
2. Index pattern: `app-logs-*`
3. Timestamp field: `@timestamp`
4. Go to *Discover* to browse logs in real time.

To stop everything: `docker compose down`. Add `-v` to also wipe the data volume.

---

## 2. The big picture

When you run multiple services in production (APIs, batch jobs, ML pipelines), you can't SSH into each container to read logs. You centralize them.

```
generate_logs.py  →  logs/app.log  →  Logstash  →  Elasticsearch  →  Kibana
   (Python)           (JSON file)       (parser)      (storage)         (UI)
```

Each piece has one job:
- **Generator (or a real app)** writes structured logs (JSON, one per line) to a file.
- **Logstash** tails the file, parses each line, and sends documents to Elasticsearch.
- **Elasticsearch** stores them in an index, builds inverted indexes so queries are fast.
- **Kibana** is the web UI on top of Elasticsearch — search bar, charts, dashboards.

This pattern is also called the **EFK** stack when you swap Logstash for Fluentd or Fluent Bit (lighter weight).

---

## 3. Concepts, step by step

### 3.1 Why structured logs (JSON)?

Old-school logs look like this:
```
2024-04-25 10:23:14 INFO User user_42 hit /books with 200 in 35ms
```
A human reads it fine, a machine struggles. To find "all 5xx errors in the last hour", you need regex tricks.

Structured logs look like this:
```json
{"timestamp": "2024-04-25T10:23:14Z", "level": "INFO", "user_id": "user_42", "path": "/books", "status_code": 200, "latency_ms": 35}
```
Now Elasticsearch can index every field and you can do precise queries: `status_code >= 500 AND path: /books`.

The Python generator in this repo emits JSON directly — that's the modern way. Most logging libraries (`structlog` in Python, `pino` in Node) support it natively.

### 3.2 Elasticsearch — what it actually is

Elasticsearch is **a document-oriented NoSQL database optimized for search and analytics**, built on top of Apache Lucene.

Key concepts:

| Term       | Meaning                                                            | SQL analogy   |
|------------|--------------------------------------------------------------------|---------------|
| Index      | A collection of documents (e.g. `app-logs-2024.04.25`)             | Table         |
| Document   | A JSON object stored in an index                                   | Row           |
| Field      | A property of the document (e.g. `status_code`)                    | Column        |
| Mapping    | The schema of an index (which fields, which types)                 | Table schema  |
| Shard      | A horizontal partition of an index, for scaling                    | Partition     |

Why is it fast? Because it builds an **inverted index**: instead of "row 1 has these fields", it stores "the value `error` appears in documents 1, 7, 23". Searching becomes a hash lookup, not a table scan.

In this demo, indexes are named `app-logs-YYYY.MM.dd`. That's a common pattern: **time-based indices**. Every day a new index is created. Old data can be archived or deleted by dropping the old indices, which is way faster than `DELETE FROM logs WHERE date < ...`.

### 3.3 Logstash — the pipeline

Logstash configs always have three sections: `input`, `filter`, `output`.

```ruby
input {
  file {
    path => "/logs/app.log"
    codec => "json"          # parse each line as JSON automatically
  }
}

filter {
  date {
    match => [ "timestamp", "ISO8601" ]
    target => "@timestamp"   # use our timestamp field as the canonical event time
  }
}

output {
  elasticsearch {
    hosts => ["http://elasticsearch:9200"]
    index => "app-logs-%{+YYYY.MM.dd}"
  }
}
```

Logstash is heavy because it runs on the JVM. In production today, many teams replace it with **Fluent Bit** (much smaller, written in C) or **Vector** (Rust). But the concept is the same: a daemon that collects, transforms, and forwards.

### 3.4 Kibana — querying and visualizing

Once data is in Elasticsearch, Kibana lets you:
- **Discover**: free-text and field-based search across logs
- **Lens / Visualizations**: build charts (time series, histograms, pie charts)
- **Dashboards**: combine charts on a single page
- **Alerts**: trigger notifications when a metric crosses a threshold

Useful queries to try in Discover with this demo:

| Query                          | Meaning                          |
|--------------------------------|----------------------------------|
| `status_code: 500`             | All server errors                |
| `status_code >= 400`           | All client + server errors       |
| `latency_ms > 100`             | Slow requests                    |
| `method: POST AND status_code: 201` | Successful creations        |
| `path: "/items/{id}"`          | Hits on the detail endpoint      |

### 3.5 The "@timestamp" field

Every event in Elasticsearch needs a primary timestamp for time-based filtering. By convention it's called `@timestamp`. The Logstash `date` filter takes the `timestamp` field from your JSON and copies it onto `@timestamp`. Without it, Kibana wouldn't know how to sort or do time-based dashboards.

### 3.6 Indexing strategy and retention

In real life:
- High-volume logs go into daily (or hourly) indices.
- Old indices are moved to cheaper storage (warm/cold tiers) or deleted via **ILM** (Index Lifecycle Management).
- Critical indexes are replicated across nodes for availability.

This demo uses one Elasticsearch node with no replicas — fine for learning, never for production.

### 3.7 Why containers and Docker Compose?

Running ES + Logstash + Kibana on your laptop natively is painful: JVM tuning, version mismatches, Java installs. Docker Compose lets you describe the full stack in YAML and bring it up with one command. **Reproducibility is the win** — same stack runs on any laptop with Docker.

---

## 4. Each ELK piece vs its modern alternative

Each brick of ELK has a popular alternative. Knowing them is useful — many teams now run hybrid stacks instead of pure ELK.

| ELK piece     | Role                  | Most common alternative              |
|---------------|-----------------------|--------------------------------------|
| Elasticsearch | Store + search        | **Loki** (Grafana Labs), OpenSearch  |
| Logstash      | Ingestion pipeline    | **Fluent Bit**, **Vector**, Filebeat |
| Kibana        | UI / dashboards       | **Grafana**                          |

### 4.1 Logstash vs Fluent Bit (and Vector)

Logstash has been losing ground since ~2020. The reason is simple: **resource footprint**.

| Aspect              | Logstash                          | Fluent Bit                         | Vector                              |
|---------------------|-----------------------------------|------------------------------------|-------------------------------------|
| Language            | JRuby on the JVM                  | C                                  | Rust                                |
| Memory              | ~500 MB+                          | ~5 MB (≈100× lighter)              | ~30 MB                              |
| Startup time        | 10–30 s                           | Instant                            | Fast                                |
| Config syntax       | Logstash DSL (ruby-like)          | Simple INI / YAML                  | TOML                                |
| Plugin ecosystem    | Very rich                         | Smaller but covers ~90% of cases   | Growing fast                        |
| Best fit            | Heavy transformations, legacy stacks | Containers, Kubernetes sidecars  | Modern observability pipelines      |

**In Kubernetes especially, deploying one Logstash per node is too heavy** — Fluent Bit (often as a DaemonSet) has become the de facto standard.

In this demo I kept Logstash because it's the canonical ELK component and the syntax (`input → filter → output`) is the clearest way to learn the concept of an ingestion pipeline. In a real project today, I'd probably reach for Fluent Bit or Vector.

### 4.2 Kibana vs Grafana

This is the most interesting comparison, because they overlap heavily on dashboards.

| Aspect              | Kibana                              | Grafana                                          |
|---------------------|-------------------------------------|--------------------------------------------------|
| Origin              | Built specifically for Elasticsearch| Built multi-source from the start                |
| Data sources        | Elasticsearch, OpenSearch           | Prometheus, Loki, Elasticsearch, Postgres, MySQL, InfluxDB, ClickHouse, BigQuery… |
| Logs UX             | Excellent (Discover view)           | Good with Loki, decent with Elasticsearch        |
| Metrics UX          | Possible but not its strength       | Its core strength                                |
| Alerting            | Yes (built-in)                      | Yes, very widely used                            |
| Best fit            | Pure-Elastic stacks                 | Hybrid stacks (logs + metrics + traces in one UI)|

A common pattern today: **use Grafana on top of Elasticsearch instead of Kibana**, because the team already runs Grafana for Prometheus metrics and prefers a single dashboard UI. Kibana stays useful when the whole stack is Elastic and you want features like the Discover view, which is genuinely better for free-form log exploration.

### 4.3 Elasticsearch vs Loki — a quick word

For completeness: **Loki** (from Grafana Labs) is a log database designed differently from Elasticsearch.

- Elasticsearch indexes the **content** of every log line → fast full-text search, but storage and CPU cost is high.
- Loki only indexes **labels** (e.g. `service=api, level=error`) and stores the log body compressed → much cheaper, but you can't do free-form search inside the message as fast.

Loki is often the right choice in Kubernetes-native, cost-sensitive setups. Elasticsearch wins when you actually need full-text search across log content (security analytics, debugging gnarly stack traces).

### 4.4 The bigger picture: ELK stack vs "Postgres + Prom/Grafana" stack

Zooming out: ELK is one of two big patterns in the observability world today.

| Concern              | ELK pattern                      | Postgres + Prom/Grafana pattern              |
|----------------------|----------------------------------|----------------------------------------------|
| Logs                 | Elasticsearch + Logstash + Kibana| Loki + Grafana — or Postgres with `pg_search`|
| Metrics              | Needs to add Prometheus or Beats | **Prometheus** natively (its job)            |
| Alerts               | Watcher / Kibana plugins         | **Alertmanager** (very mature)               |
| Full-text search     | Excellent, designed for it       | Good with `pg_search` (BM25 in Postgres)     |
| Vector search (AI)   | kNN plugin                       | **pgvector** extension                       |
| Storage cost         | High (JVM, replicated indices)   | Moderate (reuses existing Postgres)          |
| Operational overhead | High (cluster, JVM, ILM)         | Moderate (Postgres is a known commodity)     |
| Data duplication     | Yes (DB + Elasticsearch copy)    | No (everything stays in Postgres)            |
| Consistency          | Eventually consistent            | ACID (strong)                                |
| Sweet spot           | Petabyte-scale logs, full-text-heavy products | Existing Postgres shop, up to ~100M docs |

**Why this comparison matters:** since 2023, Postgres has gained two extensions that quietly cannibalize Elasticsearch use cases:

- **`pgvector`** turns Postgres into a vector database for semantic search and RAG, alongside relational data.
- **`pg_search`** (by ParadeDB) brings BM25 — the same ranking algorithm Elasticsearch uses — into Postgres with comparable performance up to hundreds of millions of rows.

The trade-off:
- You have **less than ~100M documents** and CRUD-heavy data? → Postgres alone often does the job. One database, no sync problem, lower ops cost.
- You have **terabytes of logs per day, or search relevance is core to the product** (e-commerce, security analytics)? → Elasticsearch still wins on raw scale and feature depth.

In a real industrial company with worldwide sites generating logs, ELK still has a strong place. But for a small team building an internal data product on top of an existing Postgres or a Snowflake warehouse, the simpler Postgres-centric stack is increasingly attractive.

---

## 5. Files in this repo

```
docker-compose.yml   # the three services and how they wire together
logstash.conf        # the input → filter → output pipeline
generate_logs.py     # writes JSON logs to logs/app.log
README.md            # you are here
```

---

## 6. Things this demo deliberately doesn't do

- **No security.** `xpack.security.enabled=false` makes the stack open. Fine on localhost, never in production.
- **Single-node Elasticsearch.** No replicas, no high availability.
- **No retention policy.** The index keeps growing. In production you'd set up ILM to roll over and delete.
- **No real application.** A real setup would have a Filebeat agent on each app server tailing real logs, not a Python generator.
- **No alerting.** Kibana supports alerts, not configured here.

These are exactly the things you'd add when going from "I understand the stack" to "I run it for a team".

---

## 7. Stack

Elasticsearch 8.15, Logstash 8.15, Kibana 8.15, Python 3.11+, Docker Compose.
