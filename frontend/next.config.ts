// Copyright (c) 2026 Vlad Tairovit. Todos os direitos reservados.
// QuantumOne: uso, cópia e distribuição só com autorização escrita do autor (ver LICENSE).
import type { NextConfig } from "next";

function seconds(value: string | undefined, fallback: number) {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

// A análise unificada (POST /analise) percorre a fila de LLMs em sequência e pode
// levar minutos; o proxy precisa esperar mais que o maior tempo limite da API.
const PROXY_TIMEOUT_SECONDS = Math.max(
  seconds(process.env.OPTIMIZATION_TIMEOUT_SECONDS, 60),
  seconds(process.env.API_TIMEOUT_SECONDS, 60),
  seconds(process.env.ANALISE_TIMEOUT_SECONDS, 900),
) + 15;

// Sem recursos externos: tudo vem da própria origem. 'unsafe-inline' cobre os scripts de inicialização do
// Next.js e os estilos do React/CodeMirror; blob: cobre as texturas do modelo 3D e os arquivos exportados.
// O servidor de desenvolvimento precisa de 'unsafe-eval' para o recarregamento rápido.
const CONTENT_SECURITY_POLICY = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "production" ? "" : " 'unsafe-eval'"}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "media-src 'self' data: blob:",
  "worker-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // Não gerar AGENTS.md durante o next dev.
  agentRules: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: (process.env.API_INTERNAL_URL || "http://api:8000") + "/:path*" }];
  },
  experimental: {
    proxyTimeout: PROXY_TIMEOUT_SECONDS * 1000,
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
        { key: "Content-Security-Policy", value: CONTENT_SECURITY_POLICY },
      ],
    }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
