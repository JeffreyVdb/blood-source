import * as t from '#texts/releases';
import type { ReleaseData } from '../../api/shapes-releases';
import { Answered } from '../../app/Answered';
import { Heading, Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { TextShape } from '../../design/Shape';
import { releasesAddress } from './addresses';
import { ReleaseCard } from './ReleaseCard';

/** `/{owner}/{repo}/releases/tag/{tag}`. A tag without a release leads to its files. */
export default function ReleasePage() {
  const page = usePage<ReleaseData>();
  return (
    <Answered page={page()} waiting={<TextShape title={t.title} />}>
      {(data) => (
        <Page title={data().release.name} heading="own">
          <p>
            <a href={releasesAddress(data().repo)}>{t.all}</a>
          </p>
          <article class="sheet release">
            <ReleaseCard
              repo={data().repo}
              release={data().release}
              latest={data().is_latest}
              mayWrite={data().may_write}
            >
              <Heading class="release-name">
                <span dir="auto">{data().release.name}</span>
              </Heading>
            </ReleaseCard>
          </article>
        </Page>
      )}
    </Answered>
  );
}
