// S3 MCP server (streamable HTTP, stateless) for the bundled S4 object store.
// Env: MCP_PORT (8000), AWS_S3_ENDPOINT, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
//      AWS_DEFAULT_REGION, S3_BUCKET (default bucket), S3_PREFIX (jobs), MCP_READONLY
import http from "node:http";
import {
  S3Client, ListBucketsCommand, ListObjectsV2Command, GetObjectCommand,
  PutObjectCommand, DeleteObjectCommand, CreateBucketCommand,
} from "@aws-sdk/client-s3";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { z } from "zod";

const env = (k, d = "") => process.env[k] ?? d;
const PORT = Number(env("MCP_PORT", "8000"));
const DEFAULT_BUCKET = env("S3_BUCKET", "agent-jobs");
const PREFIX = env("S3_PREFIX", "jobs").replace(/^\/+|\/+$/g, "");
const READONLY = ["1", "true", "yes"].includes(env("MCP_READONLY").toLowerCase());
const MAX_BYTES = 1024 * 1024;

const s3 = new S3Client({
  endpoint: env("AWS_S3_ENDPOINT", "http://localhost:7480"),
  region: env("AWS_DEFAULT_REGION", "us-east-1"),
  forcePathStyle: true,
});

const text = (obj) => ({ content: [{ type: "text", text: typeof obj === "string" ? obj : JSON.stringify(obj, null, 2) }] });
const fail = (e) => ({ isError: true, content: [{ type: "text", text: `${e.name ?? "Error"}: ${e.message}` }] });
const guard = (fn) => async (a) => { try { return await fn(a); } catch (e) { return fail(e); } };

async function listAll(Bucket, Prefix, Delimiter) {
  const out = { keys: [], prefixes: [] };
  let ContinuationToken;
  do {
    const r = await s3.send(new ListObjectsV2Command({ Bucket, Prefix, Delimiter, ContinuationToken }));
    for (const o of r.Contents ?? []) out.keys.push({ key: o.Key, size: o.Size, modified: o.LastModified });
    for (const p of r.CommonPrefixes ?? []) out.prefixes.push(p.Prefix);
    ContinuationToken = r.NextContinuationToken;
  } while (ContinuationToken);
  return out;
}

async function readObject(Bucket, Key) {
  const r = await s3.send(new GetObjectCommand({ Bucket, Key }));
  const buf = Buffer.from(await r.Body.transformToByteArray());
  const truncated = buf.length > MAX_BYTES;
  return { key: Key, size: buf.length, truncated, content: buf.subarray(0, MAX_BYTES).toString("utf8") };
}

function buildServer() {
  const server = new McpServer({ name: "s4-s3", version: "0.1.0" });
  const bucket = z.string().optional().describe(`Bucket name (default: ${DEFAULT_BUCKET})`);

  server.tool("list_buckets", "List all S3 buckets.", {}, guard(async () => {
    const r = await s3.send(new ListBucketsCommand({}));
    return text((r.Buckets ?? []).map((b) => ({ name: b.Name, created: b.CreationDate })));
  }));

  server.tool("list_objects", "List objects under a prefix (recursive unless delimiter is set).",
    { bucket, prefix: z.string().default(""), delimiter: z.string().optional() },
    guard(async ({ bucket: b, prefix, delimiter }) => text(await listAll(b ?? DEFAULT_BUCKET, prefix, delimiter))));

  server.tool("get_object", `Read a text object (truncated at ${MAX_BYTES} bytes).`,
    { bucket, key: z.string() },
    guard(async ({ bucket: b, key }) => text(await readObject(b ?? DEFAULT_BUCKET, key))));

  server.tool("list_jobs", `List pydantic_agent jobs (${PREFIX}/<job-id>/{agent,input,output}/) with file counts.`,
    { bucket },
    guard(async ({ bucket: b }) => {
      const Bucket = b ?? DEFAULT_BUCKET;
      const { keys } = await listAll(Bucket, `${PREFIX}/`);
      const jobs = {};
      for (const { key } of keys) {
        const [id, part] = key.slice(PREFIX.length + 1).split("/");
        if (!part) continue;
        ((jobs[id] ??= { job_id: id, agent: 0, input: 0, output: 0 })[part] ??= 0);
        jobs[id][part]++;
      }
      return text({ bucket: Bucket, prefix: PREFIX, jobs: Object.values(jobs).sort((x, y) => x.job_id.localeCompare(y.job_id)) });
    }));

  server.tool("get_job", "List all files of a job and return its agent/instruction.md.",
    { job_id: z.string(), bucket },
    guard(async ({ job_id, bucket: b }) => {
      const Bucket = b ?? DEFAULT_BUCKET;
      const base = `${PREFIX}/${job_id}`;
      const { keys } = await listAll(Bucket, `${base}/`);
      if (!keys.length) return fail(new Error(`job not found: ${job_id}`));
      let instruction = null;
      try { instruction = (await readObject(Bucket, `${base}/agent/instruction.md`)).content; } catch {}
      return text({ bucket: Bucket, prefix: base, files: keys, instruction });
    }));

  if (!READONLY) {
    server.tool("put_object", "Write a text object (creates the bucket if missing).",
      { bucket, key: z.string(), content: z.string() },
      guard(async ({ bucket: b, key, content }) => {
        const Bucket = b ?? DEFAULT_BUCKET;
        await s3.send(new CreateBucketCommand({ Bucket })).catch(() => {});
        await s3.send(new PutObjectCommand({ Bucket, Key: key, Body: content }));
        return text({ bucket: Bucket, key, size: Buffer.byteLength(content) });
      }));
    server.tool("delete_object", "Delete an object.", { bucket, key: z.string() },
      guard(async ({ bucket: b, key }) => {
        await s3.send(new DeleteObjectCommand({ Bucket: b ?? DEFAULT_BUCKET, Key: key }));
        return text({ deleted: key });
      }));
  }
  return server;
}

const httpServer = http.createServer(async (req, res) => {
  const path = (req.url ?? "").split("?")[0];
  if (path === "/health") { res.writeHead(200).end("ok"); return; }
  if (path !== "/mcp") { res.writeHead(404).end(); return; }
  if (req.method !== "POST") {
    res.writeHead(405, { Allow: "POST" }).end(JSON.stringify({ jsonrpc: "2.0", error: { code: -32000, message: "Method not allowed" }, id: null }));
    return;
  }
  const chunks = [];
  for await (const c of req) chunks.push(c);
  let body;
  try { body = JSON.parse(Buffer.concat(chunks).toString() || "null"); }
  catch { res.writeHead(400).end(); return; }
  const server = buildServer();
  const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined });
  res.on("close", () => { transport.close(); server.close(); });
  await server.connect(transport);
  await transport.handleRequest(req, res, body);
});

httpServer.listen(PORT, "0.0.0.0", () =>
  console.log(`[s4-mcp] listening on :${PORT}/mcp  bucket=${DEFAULT_BUCKET} prefix=${PREFIX} readonly=${READONLY}`));
