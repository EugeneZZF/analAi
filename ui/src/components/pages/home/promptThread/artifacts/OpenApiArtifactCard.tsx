import { useMemo, useState } from 'react';
import { Button, Collapse, Space, Tabs, Tag, Typography, message } from 'antd';
import styled from 'styled-components';
import yaml from 'js-yaml';
import ApiOutlined from '@ant-design/icons/ApiOutlined';
import CopyOutlined from '@ant-design/icons/CopyOutlined';
import DownloadOutlined from '@ant-design/icons/DownloadOutlined';
import { ArtifactPayload } from '@/apollo/client/graphql/__types__';

const { Text } = Typography;
const { Panel } = Collapse;

const CardWrapper = styled.div`
  border: 1px solid var(--gray-4, #d9d9d9);
  border-radius: 6px;
  background: var(--bg-card, #ffffff);
  overflow: hidden;
  margin-bottom: 16px;
`;

const CardHeader = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--gray-4, #e8e8e8);
  background: var(--gray-2, #fafafa);
`;

const SectionLabel = styled.div`
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--gray-6, #8c8c8c);
  margin: 10px 0 6px;
`;

const SchemaPre = styled.pre`
  margin: 0;
  padding: 10px 12px;
  background: #141414;
  color: #d4d4d4;
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  font-size: 12px;
  line-height: 1.5;
  max-height: 300px;
  overflow: auto;
  border-radius: 4px;
  border: 1px solid var(--gray-4, #303030);
`;

const YamlPre = styled.pre`
  margin: 0;
  padding: 14px;
  background: #1e1e1e;
  color: #d4d4d4;
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  font-size: 12px;
  line-height: 1.55;
  max-height: 460px;
  overflow: auto;
  border-radius: 4px;
`;

const ParamRow = styled.div`
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 4px 8px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.03);
  margin-bottom: 4px;
  font-size: 12px;
`;

const METHOD_COLORS: Record<string, string> = {
  GET: 'green',
  POST: 'blue',
  PUT: 'orange',
  PATCH: 'gold',
  DELETE: 'red',
};

const HTTP_METHODS = ['get', 'post', 'put', 'patch', 'delete'] as const;

interface EndpointSummary {
  method: string;
  path: string;
  summary: string;
  tags?: string[];
}

interface ParsedEndpoint extends EndpointSummary {
  description?: string;
  parameters: any[];
  requestBody?: any;
  responses: Record<string, any>;
}

function resolveRef(
  obj: any,
  spec: any,
  seen: Set<string> = new Set(),
  depth = 0,
): any {
  if (!obj || typeof obj !== 'object' || depth > 8) return obj;
  if (Array.isArray(obj)) {
    return obj.map((item) => resolveRef(item, spec, seen, depth + 1));
  }
  if (typeof obj.$ref === 'string') {
    const refPath = obj.$ref;
    if (seen.has(refPath)) return { $circularRef: refPath };
    const nextSeen = new Set(seen);
    nextSeen.add(refPath);
    if (refPath.startsWith('#/')) {
      const parts = refPath.slice(2).split('/');
      let target: any = spec;
      for (const p of parts) {
        target = target?.[p];
      }
      if (target) {
        return resolveRef(target, spec, nextSeen, depth + 1);
      }
    }
    return obj;
  }
  const out: Record<string, any> = {};
  for (const [k, v] of Object.entries(obj)) {
    out[k] = resolveRef(v, spec, seen, depth + 1);
  }
  return out;
}

function extractMediaSchema(mediaContainer: any, spec: any): {
  contentType: string;
  schema: any;
} | null {
  const content = mediaContainer?.content;
  if (!content || typeof content !== 'object') return null;
  const contentType =
    Object.keys(content).find((k) => k.includes('json')) ||
    Object.keys(content)[0];
  if (!contentType) return null;
  const entry = content[contentType];
  const rawSchema = entry?.schema || entry?.example || entry?.examples;
  if (!rawSchema) return null;
  return {
    contentType,
    schema: resolveRef(rawSchema, spec),
  };
}

function parseOpenApiEndpoints(
  yamlText: string,
  fallbackList: EndpointSummary[],
): { spec: any; endpoints: ParsedEndpoint[] } {
  try {
    const spec = yaml.load(yamlText) as any;
    if (spec && typeof spec === 'object' && spec.paths && typeof spec.paths === 'object') {
      const parsed: ParsedEndpoint[] = [];
      for (const [pathKey, pathItem] of Object.entries<any>(spec.paths)) {
        if (!pathItem || typeof pathItem !== 'object') continue;
        const pathParams = Array.isArray(pathItem.parameters) ? pathItem.parameters : [];
        for (const method of HTTP_METHODS) {
          const op = pathItem[method];
          if (!op || typeof op !== 'object') continue;
          const opParams = Array.isArray(op.parameters) ? op.parameters : [];
          parsed.push({
            method: method.toUpperCase(),
            path: pathKey,
            summary: op.summary || op.operationId || '',
            description: op.description,
            tags: op.tags,
            parameters: [...pathParams, ...opParams].map((p) => resolveRef(p, spec)),
            requestBody: op.requestBody ? resolveRef(op.requestBody, spec) : undefined,
            responses: op.responses ? resolveRef(op.responses, spec) : {},
          });
        }
      }
      if (parsed.length > 0) {
        return { spec, endpoints: parsed };
      }
    }
  } catch {
    // Fallback to structuredData endpoints_summary if YAML is incomplete
  }

  return {
    spec: null,
    endpoints: fallbackList.map((ep) => ({
      ...ep,
      parameters: [],
      responses: {},
    })),
  };
}

interface Props {
  artifact: ArtifactPayload;
}

export default function OpenApiArtifactCard({ artifact }: Props) {
  const fallbackEndpoints: EndpointSummary[] =
    (artifact.structuredData?.endpoints_summary as EndpointSummary[]) || [];

  const { spec, endpoints } = useMemo(
    () => parseOpenApiEndpoints(artifact.content, fallbackEndpoints),
    [artifact.content, fallbackEndpoints],
  );

  const [activeTab, setActiveTab] = useState<string>(
    endpoints.length > 0 ? 'endpoints' : 'yaml',
  );

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(artifact.content);
      message.success('OpenAPI YAML скопирован');
    } catch {
      message.error('Не удалось скопировать');
    }
  };

  const handleDownload = () => {
    const blob = new Blob([artifact.content], {
      type: 'application/x-yaml;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = artifact.exportFilename || 'openapi.yaml';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <CardWrapper data-testid="artifact-card-openapi">
      <CardHeader>
        <Space size={8}>
          <ApiOutlined className="geekblue-6" />
          <Tag color="magenta" style={{ marginRight: 0 }}>
            OpenAPI 3.0
          </Tag>
          <Text strong>{artifact.title}</Text>
        </Space>
        <Space size={6}>
          <Button size="small" icon={<CopyOutlined />} onClick={handleCopy}>
            Копировать
          </Button>
          <Button
            size="small"
            type="primary"
            ghost
            icon={<DownloadOutlined />}
            onClick={handleDownload}
          >
            Скачать openapi.yaml
          </Button>
        </Space>
      </CardHeader>

      <div style={{ padding: '8px 14px 14px' }}>
        <Tabs size="small" activeKey={activeTab} onChange={setActiveTab}>
          {endpoints.length > 0 && (
            <Tabs.TabPane tab={`Endpoints (${endpoints.length})`} key="endpoints">
              <Collapse ghost style={{ border: '1px solid var(--gray-4, #303030)', borderRadius: 4 }}>
                {endpoints.map((ep, idx) => {
                  const reqMedia = ep.requestBody
                    ? extractMediaSchema(ep.requestBody, spec)
                    : null;
                  const responseEntries = Object.entries(ep.responses || {});

                  return (
                    <Panel
                      key={`${ep.method}-${ep.path}-${idx}`}
                      header={
                        <Space size={8} wrap>
                          <Tag
                            color={METHOD_COLORS[ep.method?.toUpperCase()] || 'default'}
                            style={{ minWidth: 62, textAlign: 'center', fontWeight: 600, marginRight: 0 }}
                          >
                            {ep.method}
                          </Tag>
                          <Text code>{ep.path}</Text>
                          <Text type="secondary">{ep.summary}</Text>
                        </Space>
                      }
                    >
                      {ep.description && (
                        <div style={{ marginBottom: 8 }}>
                          <Text type="secondary">{ep.description}</Text>
                        </div>
                      )}

                      {ep.parameters.length > 0 && (
                        <>
                          <SectionLabel>Parameters</SectionLabel>
                          {ep.parameters.map((param: any, pIdx: number) => (
                            <ParamRow key={`${param.name}-${pIdx}`}>
                              <Text code>{param.name}</Text>
                              <Tag>{param.in || 'query'}</Tag>
                              {param.required && <Tag color="red">required</Tag>}
                              <Text type="secondary">
                                {param.schema?.type || 'string'}
                                {param.description ? ` — ${param.description}` : ''}
                              </Text>
                            </ParamRow>
                          ))}
                        </>
                      )}

                      {reqMedia && (
                        <>
                          <SectionLabel>
                            Request Body ({reqMedia.contentType})
                          </SectionLabel>
                          <SchemaPre>
                            {JSON.stringify(reqMedia.schema, null, 2)}
                          </SchemaPre>
                        </>
                      )}

                      {responseEntries.length > 0 && (
                        <>
                          <SectionLabel>Responses</SectionLabel>
                          {responseEntries.map(([code, resp]: [string, any]) => {
                            const respMedia = extractMediaSchema(resp, spec);
                            const isSuccess = code.startsWith('2');
                            return (
                              <div key={code} style={{ marginBottom: 8 }}>
                                <Space size={8} style={{ marginBottom: respMedia ? 4 : 0 }}>
                                  <Tag color={isSuccess ? 'green' : 'volcano'}>{code}</Tag>
                                  <Text>{resp?.description || ''}</Text>
                                </Space>
                                {respMedia && (
                                  <SchemaPre>
                                    {JSON.stringify(respMedia.schema, null, 2)}
                                  </SchemaPre>
                                )}
                              </div>
                            );
                          })}
                        </>
                      )}

                      {!ep.parameters.length && !reqMedia && responseEntries.length === 0 && (
                        <Text type="secondary">
                          Детальные схемы не указаны — см. вкладку OpenAPI YAML.
                        </Text>
                      )}
                    </Panel>
                  );
                })}
              </Collapse>
            </Tabs.TabPane>
          )}
          <Tabs.TabPane tab="OpenAPI YAML" key="yaml">
            <YamlPre>{artifact.content}</YamlPre>
          </Tabs.TabPane>
        </Tabs>
      </div>
    </CardWrapper>
  );
}
