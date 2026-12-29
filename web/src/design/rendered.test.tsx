import { render } from '@solidjs/web';
import { flush } from 'solid-js';
import { expect, it } from 'vitest';
import { Rendered } from './Rendered';

it('words what the server adds to Markdown', async () => {
  const place = document.createElement('div');
  const stop = render(
    () => (
      <Rendered
        html={
          '<h2>Set up<a class="anchor" href="#a" aria-label="x"></a></h2><div class="table" aria-label="x"></div>' +
          '<li class="task"><input type="checkbox" disabled checked aria-label="x"></li>' +
          '<li class="task"><p><input type="checkbox" disabled aria-label="x"> loose</p></li>' +
          '<div class="alert tip"><p class="alert-title">x</p></div>' +
          '<a class="remote-image" href="https://e.org">Image: a: b</a><a class="remote-image">Image from e.org</a>' +
          '<a href="/"><span class="remote-image">build</span></a>' +
          '<a class="footnote-ref" aria-label="x">1</a><a class="footnote-back" aria-label="Back to reference 1-2">x</a>'
        }
      />
    ),
    place,
  );
  flush();
  await Promise.resolve();
  const labels = [...place.querySelectorAll('[aria-label]')].map((el) => el.ariaLabel);
  expect(labels).toEqual([
    'Link to this section: Set up',
    'Table',
    'Done',
    'Not done',
    'Footnote 1',
    'Back to reference 1-2',
  ]);
  expect(place.querySelector('.alert-title')!.textContent).toBe('Tip');
  expect([...place.querySelectorAll('.remote-image')].map((el) => el.textContent)).toEqual([
    'Image: a: b',
    'Image from e.org',
    'build',
  ]);
  stop();
});
