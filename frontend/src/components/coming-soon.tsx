// Placeholder for pages not built yet: shows what the page is for and which endpoints it will use.
export function ComingSoon({ title, requirements, endpoints, notes }: { title: string; requirements: string; endpoints: string[]; notes?: string }) {
  return (
    <div className="max-w-2xl space-y-4">
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="text-sm text-muted-foreground">Not built yet. Requirements: {requirements}</p>
      {notes && <p className="text-sm">{notes}</p>}
      <div className="rounded-md border bg-neutral-50 p-4 text-sm">
        <div className="mb-2 font-medium">Endpoints this page will use</div>
        <ul className="list-disc pl-5 font-mono text-xs">{endpoints.map((e) => <li key={e}>{e}</li>)}</ul>
      </div>
    </div>
  );
}
