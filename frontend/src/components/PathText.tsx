import { Fragment } from "react";

const LONG_NAME = /(\S{17,})/;
const BETWEEN_FOLDERS = /[^/]*\/+|[^/]+/g;
const BETWEEN_NAMES = /[^/._]*[/._]+|[^/._]+/g;

/** Text that may break after every "/". Names of more than 16 characters may also break after a dot or an underscore. */
export function PathText({ text }: { text: string }) {
  return text.split(LONG_NAME).map((part, index) => {
    // split() puts the long names at the odd places.
    const pieces = part.match(index % 2 === 0 ? BETWEEN_FOLDERS : BETWEEN_NAMES) ?? [];
    return pieces.map((piece, at) => (
      <Fragment key={`${index}-${at}`}>
        {at > 0 && <wbr />}
        {piece}
      </Fragment>
    ));
  });
}
