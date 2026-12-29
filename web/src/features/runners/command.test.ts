import { describe, expect, it } from 'vitest';
import {
  buildAddCommand,
  buildUpdateCommand,
  DEFAULT_DATA_DIR,
  defaultSetupValues,
  firstErrorField,
  hasErrors,
  isAdvancedField,
  normalizeDataDir,
  parseRefuse,
  shellQuote,
  validateSetup,
  type SetupValues,
} from './command';

const SITE = 'https://git.example.com';
const START = `(script=$(mktemp) && trap 'rm -f -- "$script"' EXIT && curl -qfsS`;
const INSTALL = `${START} --proto '=https' '${SITE}/api/blood-source/v1/runner/install.sh' -o "$script" && sudo bash "$script" --runner --from-server --server '${SITE}' --code-file -`;
const withCA = (file: string) =>
  INSTALL.replace(" --proto '=https'", ` --proto '=https' --cacert '${file}'`);

function withValues(mode: 'add' | 'edit', overrides: Partial<SetupValues>): SetupValues {
  return { ...defaultSetupValues(mode), ...overrides };
}

describe('shellQuote', () => {
  it('quotes every value, including ordinary words and embedded quotes', () => {
    expect(shellQuote('runner')).toBe("'runner'");
    expect(shellQuote('')).toBe("''");
    expect(shellQuote('build box 1')).toBe("'build box 1'");
    expect(shellQuote("Ada's runner")).toBe("'Ada'\\''s runner'");
    expect(shellQuote('$(rm -rf /)')).toBe("'$(rm -rf /)'");
  });
});

describe('buildAddCommand', () => {
  it('produces the exact minimal command when all options stay at default', () => {
    expect(buildAddCommand(SITE, false, defaultSetupValues('add'))).toBe(INSTALL + ')');
  });

  it('can join with a local binary using the same options and a prompted code', () => {
    expect(buildAddCommand(SITE, false, withValues('add', { name: 'Lab', jobs: '2' }), true)).toBe(
      `sudo ./blood-source runner setup --server '${SITE}' --code-file - --name 'Lab' --jobs '2'`,
    );
  });

  it('only offers the installer over HTTPS or loopback HTTP and uses the origin', () => {
    const values = defaultSetupValues('add');
    for (const address of [
      'http://git.example.com',
      'ftp://localhost',
      "https://a'b.example",
      'relative',
    ]) {
      expect(buildAddCommand(address, false, values)).toBeUndefined();
    }
    expect(buildAddCommand('https://localhost', false, values)).toContain(
      "--proto '=https' --noproxy '*'",
    );
    expect(validateSetup(withValues('add', { name: '-name', caFile: '-file' }), 'add')).toEqual({
      name: 'setupNameBad',
      caFile: 'caFileBad',
    });
    expect(buildAddCommand(SITE + '/path?query', false, values)).toBe(INSTALL + ')');
  });

  it('bypasses proxies on loopback and reads the code from the terminal', () => {
    const site = 'http://127.0.0.1:8000';
    expect(buildAddCommand(site, true, defaultSetupValues('add'))).toBe(
      `${START} --noproxy '*' '${site}/api/blood-source/v1/runner/install.sh' -o "$script" && sudo bash "$script" --runner --server '${site}' --code-file -)`,
    );
  });

  it('emits flags in predictable order with safe quoting and default data-dir omitted', () => {
    const values = withValues('add', {
      name: "Ada's builder",
      resources: 'custom',
      memory: '16G',
      cpus: '4.5',
      jobs: '3',
      disk: '100G',
      dataDir: `${DEFAULT_DATA_DIR}/`,
      refuse: '203.0.113.0/24,\n 2001:db8::1 ,',
      caFile: '/etc/ssl/certs/local-ca.pem',
      yes: true,
    });
    expect(buildAddCommand(SITE, false, values)).toBe(
      [
        withCA('/etc/ssl/certs/local-ca.pem'),
        "--name 'Ada'\\''s builder'",
        "--memory '16g'",
        "--cpus '4.5'",
        "--jobs '3'",
        "--disk '100g'",
        "--refuse '203.0.113.0/24'",
        "--refuse '2001:db8::1'",
        "--ca-file '/etc/ssl/certs/local-ca.pem'",
        '--yes)',
      ].join(' '),
    );
  });

  it('emits --memory all --cpus all for whole machine and strips single trailing slash on custom data-dir', () => {
    const values = withValues('add', {
      resources: 'all',
      dataDir: '/data/blood-source-runner/',
    });
    expect(buildAddCommand(SITE, false, values)).toBe(
      `${INSTALL} --memory 'all' --cpus 'all' --data-dir '/data/blood-source-runner')`,
    );
  });

  it('allows custom mode with only memory or only cpus specified', () => {
    expect(
      buildAddCommand(SITE, false, withValues('add', { resources: 'custom', memory: '8g' })),
    ).toBe(`${INSTALL} --memory '8g')`);
    expect(
      buildAddCommand(SITE, false, withValues('add', { resources: 'custom', cpus: 'ALL' })),
    ).toBe(`${INSTALL} --cpus 'all')`);
  });

  it('ignores leftover custom memory and cpus when resources is not custom', () => {
    expect(
      buildAddCommand(
        SITE,
        false,
        withValues('add', { resources: 'default', memory: '99m', cpus: 'bad' }),
      ),
    ).toBe(INSTALL + ')');
  });
});

describe('buildUpdateCommand', () => {
  it('produces minimal reconfigure command when keeping defaults', () => {
    expect(buildUpdateCommand(defaultSetupValues('edit'))).toBe('sudo blood-source runner setup');
  });

  it('omits add-only flags even if present on values', () => {
    const values = withValues('edit', {
      name: 'ignored-name',
      disk: '200g',
      dataDir: '/data/other',
      resources: 'custom',
      memory: '32g',
      cpus: '8',
      jobs: '4',
      refuse: '198.51.100.0/24',
      caFile: '/etc/ssl/certs/corp.pem',
      yes: true,
    });
    expect(buildUpdateCommand(values)).toBe(
      "sudo blood-source runner setup --memory '32g' --cpus '8' --jobs '4' --refuse '198.51.100.0/24' --ca-file '/etc/ssl/certs/corp.pem' --yes",
    );
  });

  it('supports whole machine mode when updating', () => {
    expect(buildUpdateCommand(withValues('edit', { resources: 'all' }))).toBe(
      "sudo blood-source runner setup --memory 'all' --cpus 'all'",
    );
  });
});

describe('validateSetup', () => {
  it('accepts defaults in both modes', () => {
    expect(validateSetup(defaultSetupValues('add'), 'add')).toEqual({});
    expect(validateSetup(defaultSetupValues('edit'), 'edit')).toEqual({});
    expect(hasErrors({})).toBe(false);
    expect(firstErrorField({})).toBeUndefined();
  });

  it('validates custom memory including boundaries and all', () => {
    expect(validateSetup(withValues('add', { resources: 'custom' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { resources: 'custom', memory: 'all' }), 'add')).toEqual(
      {},
    );
    expect(validateSetup(withValues('add', { resources: 'custom', memory: 'ALL' }), 'add')).toEqual(
      {},
    );
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '512m' }), 'add'),
    ).toEqual({});
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '0.5g' }), 'add'),
    ).toEqual({});
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '536870912' }), 'add'),
    ).toEqual({});
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '1.25t' }), 'add'),
    ).toEqual({});
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '511m' }), 'add'),
    ).toEqual({ memory: 'memoryBad' });
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '536870911' }), 'add'),
    ).toEqual({ memory: 'memoryBad' });
    expect(validateSetup(withValues('add', { resources: 'custom', memory: '8gb' }), 'add')).toEqual(
      { memory: 'memoryBad' },
    );
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '1.2345g' }), 'add'),
    ).toEqual({ memory: 'memoryBad' });
    expect(validateSetup(withValues('add', { resources: 'custom', memory: '-4g' }), 'add')).toEqual(
      { memory: 'memoryBad' },
    );
    // Ignored outside custom mode.
    expect(
      validateSetup(withValues('add', { resources: 'default', memory: 'nope' }), 'add'),
    ).toEqual({});
    expect(
      validateSetup(withValues('edit', { resources: 'keep', memory: 'nope' }), 'edit'),
    ).toEqual({});
  });

  it('validates custom cpus including boundaries and all', () => {
    expect(validateSetup(withValues('edit', { resources: 'custom', cpus: 'all' }), 'edit')).toEqual(
      {},
    );
    expect(validateSetup(withValues('edit', { resources: 'custom', cpus: '0.1' }), 'edit')).toEqual(
      {},
    );
    expect(
      validateSetup(withValues('edit', { resources: 'custom', cpus: '4096' }), 'edit'),
    ).toEqual({});
    expect(
      validateSetup(withValues('edit', { resources: 'custom', cpus: '1.525' }), 'edit'),
    ).toEqual({});
    expect(
      validateSetup(withValues('edit', { resources: 'custom', cpus: '0.099' }), 'edit'),
    ).toEqual({ cpus: 'cpusBad' });
    expect(
      validateSetup(withValues('edit', { resources: 'custom', cpus: '4096.001' }), 'edit'),
    ).toEqual({ cpus: 'cpusBad' });
    expect(
      validateSetup(withValues('edit', { resources: 'custom', cpus: '1.2345' }), 'edit'),
    ).toEqual({ cpus: 'cpusBad' });
    expect(validateSetup(withValues('edit', { resources: 'custom', cpus: '0' }), 'edit')).toEqual({
      cpus: 'cpusBad',
    });
  });

  it('validates jobs between 1 and 64', () => {
    expect(validateSetup(withValues('add', { jobs: '1' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { jobs: '64' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { jobs: '0' }), 'add')).toEqual({ jobs: 'jobsBad' });
    expect(validateSetup(withValues('add', { jobs: '65' }), 'add')).toEqual({ jobs: 'jobsBad' });
    expect(validateSetup(withValues('add', { jobs: '2.5' }), 'add')).toEqual({ jobs: 'jobsBad' });
    expect(validateSetup(withValues('add', { jobs: 'abc' }), 'add')).toEqual({ jobs: 'jobsBad' });
  });

  it('validates dataDir rules and reserved directories in add mode only', () => {
    expect(normalizeDataDir('/data/runner/')).toBe('/data/runner');
    expect(normalizeDataDir('/')).toBe('/');
    expect(
      validateSetup(withValues('add', { dataDir: '/data/blood-source-runner' }), 'add'),
    ).toEqual({});
    expect(validateSetup(withValues('add', { dataDir: '/etcetera/runner' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { dataDir: '/var/running/one' }), 'add')).toEqual({});

    for (const dataDir of ['/home/runner', '/srv/runner', '/mnt/disk-2/runner']) {
      expect(validateSetup(withValues('add', { dataDir }), 'add')).toEqual({});
    }

    const badDirs = [
      'relative/path',
      '/',
      '/data//runner',
      '/data/runner//',
      '/data/./runner',
      '/data/../runner',
      '/data/.hidden',
      '/data/-dash',
      '/data/with space',
      `/data/${'a'.repeat(180)}`,
      '/bin',
      '/boot/x',
      '/dev/shm',
      '/etc',
      '/etc/blood-source',
      '/home',
      '/lib',
      '/lib32/x',
      '/lib64/x',
      '/proc/1',
      '/root/runner',
      '/run/runner',
      '/sbin',
      '/sys/fs',
      '/tmp/runner',
      '/usr/local/runner',
      '/var',
      '/var/lib',
      '/var/lib/another',
      '/var/cache/runner',
      '/var/log',
      '/var/spool',
      '/srv',
      '/opt',
      '/mnt',
      '/media',
      '/var/tmp/runner',
      '/var/run/runner',
    ];
    for (const dir of badDirs) {
      expect(validateSetup(withValues('add', { dataDir: dir }), 'add'), dir).toEqual({
        dataDir: 'dataDirBad',
      });
    }

    // Skipped in edit mode.
    expect(validateSetup(withValues('edit', { dataDir: '/etc/bad' }), 'edit')).toEqual({});
  });

  it('enforces the escaped systemd mount-unit + staging suffix length limit on hyphen-heavy dataDir paths', () => {
    // '/data/' + 'a-'.repeat(43) + 'aaaaaa' -> escaped + '/state' is 232 bytes, + '.mount.blood-source-new' (23) = 255.
    const atLimit = `/data/${'a-'.repeat(43)}aaaaaa`;
    const overLimit = `/data/${'a-'.repeat(43)}aaaaaaa`;
    expect(atLimit.length).toBeLessThan(180);
    expect(overLimit.length).toBeLessThan(180);
    expect(validateSetup(withValues('add', { dataDir: atLimit }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { dataDir: overLimit }), 'add')).toEqual({
      dataDir: 'dataDirBad',
    });
  });

  it('validates disk size >= 3 GiB and rejects u64-overflowing sizes in add mode only', () => {
    expect(validateSetup(withValues('add', { disk: '3g' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { disk: '3221225472' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { disk: '100G' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { disk: '10000t' }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { disk: '20000t' }), 'add')).toEqual({
      disk: 'diskBad',
    });
    expect(
      validateSetup(withValues('add', { resources: 'custom', memory: '20000t' }), 'add'),
    ).toEqual({
      memory: 'memoryBad',
    });
    expect(validateSetup(withValues('add', { disk: '2.999g' }), 'add')).toEqual({
      disk: 'diskBad',
    });
    expect(validateSetup(withValues('add', { disk: 'all' }), 'add')).toEqual({
      disk: 'diskBad',
    });
    expect(validateSetup(withValues('edit', { disk: '1g' }), 'edit')).toEqual({});
  });

  it('validates runner name UTF-8 byte length and control/bidi hazard characters in add mode only', () => {
    expect(validateSetup(withValues('add', { name: 'a'.repeat(100) }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { name: 'a'.repeat(101) }), 'add')).toEqual({
      name: 'setupNameBad',
    });
    expect(validateSetup(withValues('add', { name: 'é'.repeat(50) }), 'add')).toEqual({});
    expect(validateSetup(withValues('add', { name: 'é'.repeat(60) }), 'add')).toEqual({
      name: 'setupNameBad',
    });
    expect(validateSetup(withValues('add', { name: 'bad\nname' }), 'add')).toEqual({
      name: 'setupNameBad',
    });
    expect(validateSetup(withValues('add', { name: 'bad\u007fname' }), 'add')).toEqual({
      name: 'setupNameBad',
    });
    expect(validateSetup(withValues('add', { name: 'bad\u202ename' }), 'add')).toEqual({
      name: 'setupNameBad',
    });
    expect(validateSetup(withValues('edit', { name: 'bad\nname' }), 'edit')).toEqual({});
  });

  it('validates refuse network entries with strict IPv4, IPv6, and CIDR checks', () => {
    expect(parseRefuse(' 203.0.113.0/24 , , 2001:db8::1\n192.0.2.5 ')).toEqual([
      '203.0.113.0/24',
      '2001:db8::1',
      '192.0.2.5',
    ]);
    const valid = [
      '203.0.113.0/24',
      '198.51.100.1',
      '0.0.0.0/0',
      '2001:db8::/32',
      '::1',
      '::/0',
      '::ffff:192.0.2.1/128',
      '2001:db8:0:0:0:0:0:1',
      '1:2:3:4:5:6:192.0.2.1',
    ];
    expect(validateSetup(withValues('add', { refuse: valid.join(',\n') }), 'add')).toEqual({});

    const invalid = [
      '999.999.999.999',
      '192.0.2.1/33',
      '::/129',
      '10.0.0.1/',
      '10.0.0.1/+24',
      '10.0.0.1/-1',
      '10.0.0.1/24/8',
      '2001:db8:::1',
      '1:2:3:4:5:6:7::8',
      '1:2:3:4:5:6::192.0.2.1',
      '192.0.2.1::',
      '1.2.3',
      '192.0.2.01',
      '10.0.0.1 10.0.0.2',
      '"203.0.113.0/24"',
      'deadbeef',
    ];
    for (const entry of invalid) {
      expect(validateSetup(withValues('add', { refuse: entry }), 'add'), entry).toEqual({
        refuse: 'refuseNetworksBad',
      });
    }
  });

  it('validates and quotes caFile paths including relative paths and spaces', () => {
    expect(
      validateSetup(withValues('add', { caFile: '/etc/ssl/certs/local-ca.pem' }), 'add'),
    ).toEqual({});
    expect(validateSetup(withValues('add', { caFile: 'ca.pem' }), 'add')).toEqual({});
    expect(
      validateSetup(withValues('add', { caFile: '/etc/my certs/local ca.pem' }), 'add'),
    ).toEqual({});
    expect(buildAddCommand(SITE, false, withValues('add', { caFile: 'ca.pem' }))).toBe(
      `${withCA('ca.pem')} --ca-file 'ca.pem')`,
    );
    expect(
      buildAddCommand(SITE, false, withValues('add', { caFile: '/etc/my certs/local ca.pem' })),
    ).toBe(`${withCA('/etc/my certs/local ca.pem')} --ca-file '/etc/my certs/local ca.pem')`);
    expect(buildUpdateCommand(withValues('edit', { caFile: '/etc/my certs/local ca.pem' }))).toBe(
      "sudo blood-source runner setup --ca-file '/etc/my certs/local ca.pem'",
    );
    expect(validateSetup(withValues('add', { caFile: '/etc/ssl/ca\n.pem' }), 'add')).toEqual({
      caFile: 'caFileBad',
    });
    expect(validateSetup(withValues('add', { caFile: '/etc/ssl/ca\0.pem' }), 'add')).toEqual({
      caFile: 'caFileBad',
    });
    expect(validateSetup(withValues('add', { caFile: '/etc/ssl/ca\u202e.pem' }), 'add')).toEqual({
      caFile: 'caFileBad',
    });
  });

  it('reports field order and advanced section membership', () => {
    const errors = validateSetup(
      withValues('add', {
        resources: 'custom',
        memory: '10m',
        jobs: '99',
        dataDir: '/etc',
      }),
      'add',
    );
    expect(hasErrors(errors)).toBe(true);
    expect(firstErrorField(errors)).toBe('memory');
    expect(isAdvancedField('memory')).toBe(false);
    expect(isAdvancedField('cpus')).toBe(false);
    expect(isAdvancedField('jobs')).toBe(false);
    expect(isAdvancedField('dataDir')).toBe(true);
    expect(isAdvancedField('disk')).toBe(true);
    expect(isAdvancedField('name')).toBe(true);
    expect(isAdvancedField('refuse')).toBe(true);
    expect(isAdvancedField('caFile')).toBe(true);
  });
});
