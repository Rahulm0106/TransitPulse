export default function RouteBadge({ id, name }: { id: string; name?: string }) {
  return (
    <span className="tp-route">
      <b>{id}</b>
      {name ? <span>{name}</span> : null}
    </span>
  );
}
