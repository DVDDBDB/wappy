import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";

export default function Placeholder({ title, description, testid }) {
  return (
    <div className="space-y-6" data-testid={testid || "placeholder-page"}>
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 text-sm text-neutral-500">{description || "Coming in next phase"}</p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Coming in next phase</CardTitle>
          <CardDescription>
            This module is scaffolded but not yet built. Phase 1 delivers auth + the Meta spine.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-neutral-600">
            Data models, indexes and backend hooks for {title} are already in place — the UI arrives next.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
