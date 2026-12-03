interface Props {
  size?: number;
  color?: string;
}

export const Logo = (props: Props) => {
  const { color = '#ff8500', size = 30 } = props;
  return (
    <span
      style={{
        width: size,
        height: size,
        borderRadius: Math.round(size * 0.28),
        background: 'rgba(255, 133, 0, 0.14)',
        border: '1px solid rgba(255, 133, 0, 0.35)',
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        color: color === 'var(--gray-8)' ? '#ff8500' : color,
      }}
    >
      <svg
        width={Math.round(size * 0.58)}
        height={Math.round(size * 0.58)}
        viewBox="0 0 24 24"
        fill="currentColor"
        xmlns="http://www.w3.org/2000/svg"
      >
        <path d="M12 2L14.8 9.2L22 12L14.8 14.8L12 22L9.2 14.8L2 12L9.2 9.2L12 2Z" />
      </svg>
    </span>
  );
};
