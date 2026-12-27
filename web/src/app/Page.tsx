import { createEffect, type ParentProps } from 'solid-js';

/** A page: its heading and content, and its name in the title of the browser. */
export function Page(props: ParentProps<{ title: string }>) {
  createEffect(
    () => props.title,
    (title) => {
      document.title = `${title}: Blood Source`;
    },
  );

  return (
    <>
      <h1 class="page-title" tabindex="-1">
        {props.title}
      </h1>
      {props.children}
    </>
  );
}
