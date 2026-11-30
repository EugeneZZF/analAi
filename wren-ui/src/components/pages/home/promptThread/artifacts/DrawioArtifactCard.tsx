import { useEffect, useRef, useState, useCallback } from 'react';
import { Button, Modal, Space, Tag, Tooltip, Typography } from 'antd';
import styled from 'styled-components';
import DownloadOutlined from '@ant-design/icons/DownloadOutlined';
import EditOutlined from '@ant-design/icons/EditOutlined';
import EyeOutlined from '@ant-design/icons/EyeOutlined';
import FullscreenOutlined from '@ant-design/icons/FullscreenOutlined';
import ApartmentOutlined from '@ant-design/icons/ApartmentOutlined';
import { ArtifactPayload } from '@/apollo/client/graphql/__types__';

const { Text } = Typography;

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

const DiagramFrame = styled.iframe<{ $height: number }>`
  width: 100%;
  height: ${({ $height }) => $height}px;
  border: none;
  display: block;
  background: #ffffff;
`;

interface Props {
  artifact: ArtifactPayload;
}

const triggerDownload = (content: string, filename: string, mimeType: string) => {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
};

export default function DrawioArtifactCard({ artifact }: Props) {
  const [xml, setXml] = useState<string>(artifact.content);
  const [isEditing, setIsEditing] = useState<boolean>(false);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);

  const inlineIframeRef = useRef<HTMLIFrameElement | null>(null);
  const modalIframeRef = useRef<HTMLIFrameElement | null>(null);

  useEffect(() => {
    setXml(artifact.content);
  }, [artifact.content]);

  const handleDrawioMessage = useCallback(
    (event: MessageEvent) => {
      if (typeof event.data !== 'string') {
        return;
      }

      const targetWindow =
        isFullscreen && modalIframeRef.current?.contentWindow === event.source
          ? modalIframeRef.current.contentWindow
          : inlineIframeRef.current?.contentWindow === event.source
          ? inlineIframeRef.current.contentWindow
          : null;

      if (!targetWindow) return;

      try {
        const msg = JSON.parse(event.data);
        if (msg.event === 'init') {
          targetWindow.postMessage(
            JSON.stringify({
              action: 'load',
              xml,
              autosave: 1,
            }),
            '*',
          );
        } else if (msg.event === 'autosave' || msg.event === 'save') {
          if (msg.xml) {
            setXml(msg.xml);
          }
        } else if (msg.event === 'exit') {
          if (isFullscreen) {
            setIsFullscreen(false);
          } else {
            setIsEditing(false);
          }
        }
      } catch {
        // Ignore non-JSON postMessages
      }
    },
    [xml, isFullscreen],
  );

  useEffect(() => {
    window.addEventListener('message', handleDrawioMessage);
    return () => window.removeEventListener('message', handleDrawioMessage);
  }, [handleDrawioMessage]);

  const isBpmn = artifact.type === 'bpmn';
  const badgeColor = isBpmn ? 'geekblue' : 'green';
  const badgeLabel = isBpmn ? 'BPMN 2.0' : 'ERD';

  const drawioBaseUrl =
    process.env.NEXT_PUBLIC_DRAWIO_URL ||
    (typeof window !== 'undefined'
      ? `${window.location.protocol}//${window.location.hostname}:8082`
      : 'http://localhost:8082');

  const embedUrl = isEditing
    ? `${drawioBaseUrl}/?embed=1&proto=json&spin=1&ui=min&libraries=1&noExitBtn=1&offline=1`
    : `${drawioBaseUrl}/?embed=1&proto=json&spin=1&chrome=0&nav=1&noExitBtn=1&offline=1`;

  const fullscreenUrl = `${drawioBaseUrl}/?embed=1&proto=json&spin=1&ui=min&libraries=1&offline=1`;

  const handleDownload = () => {
    const filename = artifact.exportFilename || `${artifact.type}.drawio`;
    triggerDownload(xml, filename, 'application/xml;charset=utf-8');
  };

  return (
    <CardWrapper data-testid={`artifact-card-${artifact.type}`}>
      <CardHeader>
        <Space size={8}>
          <ApartmentOutlined className="geekblue-6" />
          <Tag color={badgeColor} style={{ marginRight: 0 }}>
            {badgeLabel}
          </Tag>
          <Text strong>{artifact.title}</Text>
        </Space>
        <Space size={6}>
          <Tooltip title={isEditing ? 'Переключить в просмотр' : 'Редактировать прямо здесь'}>
            <Button
              size="small"
              type={isEditing ? 'primary' : 'default'}
              icon={isEditing ? <EyeOutlined /> : <EditOutlined />}
              onClick={() => setIsEditing((prev) => !prev)}
            >
              {isEditing ? 'Просмотр' : 'Редактировать'}
            </Button>
          </Tooltip>
          <Tooltip title="Открыть во весь экран">
            <Button
              size="small"
              icon={<FullscreenOutlined />}
              onClick={() => setIsFullscreen(true)}
            >
              Во весь экран
            </Button>
          </Tooltip>
          <Button
            size="small"
            type="primary"
            ghost
            icon={<DownloadOutlined />}
            onClick={handleDownload}
          >
            Скачать .drawio
          </Button>
        </Space>
      </CardHeader>

      <DiagramFrame
        key={`${artifact.id}-${isEditing ? 'edit' : 'view'}`}
        ref={inlineIframeRef}
        src={embedUrl}
        $height={isEditing ? 560 : 420}
        title={artifact.title}
        allow="clipboard-read; clipboard-write"
      />

      <Modal
        visible={isFullscreen}
        onCancel={() => setIsFullscreen(false)}
        footer={[
          <Button key="download" type="primary" icon={<DownloadOutlined />} onClick={handleDownload}>
            Скачать .drawio
          </Button>,
          <Button key="close" onClick={() => setIsFullscreen(false)}>
            Закрыть
          </Button>,
        ]}
        title={
          <Space size={8}>
            <Tag color={badgeColor}>{badgeLabel}</Tag>
            <span>{artifact.title}</span>
          </Space>
        }
        width="92vw"
        style={{ top: 24 }}
        bodyStyle={{ padding: 0, height: '78vh' }}
        destroyOnClose
      >
        <DiagramFrame
          ref={modalIframeRef}
          src={fullscreenUrl}
          $height={Math.max(560, typeof window !== 'undefined' ? window.innerHeight * 0.76 : 640)}
          title={`${artifact.title} (Fullscreen)`}
          allow="clipboard-read; clipboard-write"
        />
      </Modal>
    </CardWrapper>
  );
}
