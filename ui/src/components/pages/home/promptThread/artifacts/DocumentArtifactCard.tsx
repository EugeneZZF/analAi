import { useState } from 'react';
import { Button, Dropdown, Menu, Space, Tag, Typography, message } from 'antd';
import styled from 'styled-components';
import CopyOutlined from '@ant-design/icons/CopyOutlined';
import DownloadOutlined from '@ant-design/icons/DownloadOutlined';
import DownOutlined from '@ant-design/icons/DownOutlined';
import RightOutlined from '@ant-design/icons/RightOutlined';
import FileTextOutlined from '@ant-design/icons/FileTextOutlined';
import MarkdownBlock from '@/components/editor/MarkdownBlock';
import { ArtifactPayload } from '@/apollo/client/graphql/__types__';
import { buildDocxBlob } from './docxExporter';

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
  background: var(--gray-2, #fafafa);
  cursor: pointer;
  user-select: none;
`;

const CardBody = styled.div`
  padding: 16px 18px;
  border-top: 1px solid var(--gray-4, #e8e8e8);
  max-height: 540px;
  overflow-y: auto;
`;

const TYPE_META: Record<string, { label: string; color: string }> = {
  brd: { label: 'BRD', color: 'blue' },
  srs: { label: 'SRS', color: 'purple' },
  user_stories: { label: 'User Stories', color: 'cyan' },
  use_cases: { label: 'Use Cases', color: 'orange' },
};

const downloadBlob = (blob: Blob, filename: string) => {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
};

interface Props {
  artifact: ArtifactPayload;
}

export default function DocumentArtifactCard({ artifact }: Props) {
  const [expanded, setExpanded] = useState<boolean>(true);
  const meta = TYPE_META[artifact.type] || {
    label: artifact.type.toUpperCase(),
    color: 'default',
  };

  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(artifact.content);
      message.success('Скопировано в буфер обмена');
    } catch {
      message.error('Не удалось скопировать');
    }
  };

  const handleDownloadMd = () => {
    const filename = artifact.exportFilename || `${artifact.type}.md`;
    downloadBlob(
      new Blob([artifact.content], { type: 'text/markdown;charset=utf-8' }),
      filename,
    );
  };

  const handleDownloadDocx = () => {
    const baseName = (artifact.exportFilename || artifact.type).replace(/\.md$/i, '');
    downloadBlob(buildDocxBlob(artifact.content), `${baseName}.docx`);
  };

  const exportMenu = (
    <Menu
      onClick={({ key, domEvent }) => {
        domEvent.stopPropagation();
        if (key === 'md') handleDownloadMd();
        if (key === 'docx') handleDownloadDocx();
      }}
    >
      <Menu.Item key="md">Скачать .md</Menu.Item>
      <Menu.Item key="docx">Скачать .docx</Menu.Item>
    </Menu>
  );

  return (
    <CardWrapper data-testid={`artifact-card-${artifact.type}`}>
      <CardHeader onClick={() => setExpanded((prev) => !prev)}>
        <Space size={8}>
          {expanded ? <DownOutlined className="gray-6" /> : <RightOutlined className="gray-6" />}
          <FileTextOutlined className="geekblue-6" />
          <Tag color={meta.color} style={{ marginRight: 0 }}>
            {meta.label}
          </Tag>
          <Text strong>{artifact.title}</Text>
        </Space>
        <Space size={6} onClick={(e) => e.stopPropagation()}>
          <Button size="small" icon={<CopyOutlined />} onClick={handleCopy}>
            Копировать
          </Button>
          <Dropdown overlay={exportMenu} trigger={['click']}>
            <Button size="small" type="primary" ghost icon={<DownloadOutlined />}>
              Скачать .md / .docx <DownOutlined />
            </Button>
          </Dropdown>
        </Space>
      </CardHeader>

      {expanded && (
        <CardBody>
          <MarkdownBlock content={artifact.content} />
        </CardBody>
      )}
    </CardWrapper>
  );
}
