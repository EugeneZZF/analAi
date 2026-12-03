import { ArtifactPayload } from '@/apollo/client/graphql/__types__';
import DrawioArtifactCard from './DrawioArtifactCard';
import DocumentArtifactCard from './DocumentArtifactCard';
import OpenApiArtifactCard from './OpenApiArtifactCard';

interface Props {
  artifacts?: ArtifactPayload[] | null;
}

export default function ArtifactList({ artifacts }: Props) {
  if (!artifacts || artifacts.length === 0) {
    return null;
  }

  return (
    <div className="mt-3" data-testid="analyst-artifacts-list">
      {artifacts.map((artifact) => {
        if (artifact.type === 'bpmn' || artifact.type === 'erd') {
          return <DrawioArtifactCard key={artifact.id} artifact={artifact} />;
        }
        if (artifact.type === 'openapi') {
          return <OpenApiArtifactCard key={artifact.id} artifact={artifact} />;
        }
        return <DocumentArtifactCard key={artifact.id} artifact={artifact} />;
      })}
    </div>
  );
}
