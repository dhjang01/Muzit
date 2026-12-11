import AlbumCover from './AlbumCover.jsx';

export default function PageHeader({ label, coverVariant, seed, labels, aiLabels, title, desc, actions, children }) {
  return (
    <header className="page-header">
      <AlbumCover size={140} seed={seed} labels={labels} aiLabels={aiLabels} variant={coverVariant} />
      <div className="ph-text">
        <h1>{title}</h1>
        {desc && <p className="muted">{desc}</p>}
        {children}
      </div>
      {actions && <div className="ph-actions">{actions}</div>}
    </header>
  );
}