import { Fragment } from "react";

/** Text that may break after every "/", so that a long path wraps between its folders. */
export function PathText({ text }: { text: string }) {
  return text.split("/").map((part, index) => (
    <Fragment key={index}>
      {index > 0 && <>/<wbr /></>}
      {part}
    </Fragment>
  ));
}
