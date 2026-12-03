/* eslint-disable @typescript-eslint/no-var-requires */
const path = require('path');
const withLess = require('next-with-less');
const withBundleAnalyzer = require('@next/bundle-analyzer')({
  enabled: process.env.ANALYZE === 'true',
});

const resolveAlias = {
  antd$: path.resolve(__dirname, 'src/import/antd'),
};

/** @type {import('next').NextConfig} */
const nextConfig = withLess({
  output: 'standalone',
  staticPageGenerationTimeout: 1000,
  experimental: {
    cpus: 1,
    workerThreads: false,
    outputFileTracingExcludes: {
      '*': [
        'node_modules/ace-builds/**',
        'node_modules/vega/**',
        'node_modules/vega-lite/**',
        'node_modules/vega-embed/**',
        'node_modules/reactflow/**',
      ],
    },
  },
  eslint: {
    ignoreDuringBuilds: true,
  },
  compiler: {
    // Enables the styled-components SWC transform
    styledComponents: {
      displayName: true,
      ssr: true,
    },
  },
  lessLoaderOptions: {
    additionalData: `@import "@/styles/antd-variables.less";`,
  },
  webpack: (config) => {
    config.resolve.alias = {
      ...config.resolve.alias,
      ...resolveAlias,
    };
    return config;
  },
  // routes redirect
  async redirects() {
    return [
      {
        source: '/setup',
        destination: '/setup/connection',
        permanent: true,
      },
    ];
  },
  async rewrites() {
    const drawioEndpoint =
      process.env.DRAWIO_ENDPOINT || 'http://drawio:8080';
    return [
      {
        source: '/drawio/:path*',
        destination: `${drawioEndpoint}/:path*`,
      },
    ];
  },
});

module.exports = withBundleAnalyzer(nextConfig);
