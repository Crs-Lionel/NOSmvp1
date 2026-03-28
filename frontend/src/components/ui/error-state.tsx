import { Callout, Intent } from "@blueprintjs/core";

export function ErrorState({ message }: { message: string }) {
  return (
    <Callout intent={Intent.DANGER} className="bp6-callout">
      {message}
    </Callout>
  );
}
