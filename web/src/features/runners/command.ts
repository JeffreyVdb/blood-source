/** Pure builder and validator for `blood-source runner setup` commands. */

export type SetupMode = 'add' | 'edit';
export type ResourceMode = 'default' | 'keep' | 'all' | 'custom';

export interface SetupValues {
  resources: ResourceMode;
  memory: string;
  cpus: string;
  jobs: string;
  dataDir: string;
  disk: string;
  name: string;
  refuse: string;
  caFile: string;
  yes: boolean;
}

export type FieldKey =
  'memory' | 'cpus' | 'jobs' | 'dataDir' | 'disk' | 'name' | 'refuse' | 'caFile';

export type ErrorKey =
  | 'memoryBad'
  | 'cpusBad'
  | 'jobsBad'
  | 'dataDirBad'
  | 'diskBad'
  | 'setupNameBad'
  | 'refuseNetworksBad'
  | 'caFileBad';

export type SetupErrors = Partial<Record<FieldKey, ErrorKey>>;

export const DEFAULT_DATA_DIR = '/var/lib/blood-source-runner';

const MIN_MEMORY_BYTES = 536_870_912n; // 512 MiB
const MIN_DISK_BYTES = 3_221_225_472n; // 3 GiB
const MIN_CPUS_MILLI = 100n; // 0.1
const MAX_CPUS_MILLI = 4_096_000n; // 4096
const MAX_JOBS = 64;
const MAX_DATA_DIR_LENGTH = 180;
const MAX_MOUNT_UNIT_LENGTH = 255;
const MOUNT_STAGED_SUFFIX_LENGTH = 23; // '.mount.blood-source-new'.length
const MAX_U64 = 18_446_744_073_709_551_615n;
const MAX_NAME_LENGTH = 100;
const UTF8_ENCODER = new TextEncoder();

const FIELD_ORDER: readonly FieldKey[] = [
  'memory',
  'cpus',
  'jobs',
  'dataDir',
  'disk',
  'name',
  'refuse',
  'caFile',
];

const ADVANCED_FIELDS: ReadonlySet<FieldKey> = new Set([
  'dataDir',
  'disk',
  'name',
  'refuse',
  'caFile',
]);

const RESERVED_DIRS = [
  '/bin',
  '/boot',
  '/dev',
  '/etc',
  '/lib',
  '/lib32',
  '/lib64',
  '/proc',
  '/root',
  '/run',
  '/sbin',
  '/sys',
  '/tmp',
  '/usr',
  '/var/lib',
  '/var/cache',
  '/var/log',
  '/var/spool',
  '/var/tmp',
  '/var/run',
];

const UNIT_BYTES: Record<string, bigint> = {
  '': 1n,
  k: 1024n,
  m: 1024n * 1024n,
  g: 1024n * 1024n * 1024n,
  t: 1024n * 1024n * 1024n * 1024n,
};

const SIZE_PATTERN = /^(\d+)(?:\.(\d{1,3}))?([kmgt])?$/;
const CPUS_PATTERN = /^(\d+)(?:\.(\d{1,3}))?$/;
const JOBS_PATTERN = /^\d+$/;
const DATA_DIR_CHARS = /^[A-Za-z0-9._/-]+$/;
const IPV4_OCTET = /^(?:0|[1-9]\d{0,2})$/;
const IPV6_GROUP = /^[0-9a-fA-F]{1,4}$/;
const DIGITS_ONLY = /^\d+$/;

/** Blank starting options for adding a new runner or reconfiguring an existing one. */
export function defaultSetupValues(mode: SetupMode): SetupValues {
  return {
    resources: mode === 'add' ? 'default' : 'keep',
    memory: '',
    cpus: '',
    jobs: '',
    dataDir: '',
    disk: '',
    name: '',
    refuse: '',
    caFile: '',
    yes: false,
  };
}

/** Whether a field sits inside the collapsible Advanced options section. */
export function isAdvancedField(field: FieldKey): boolean {
  return ADVANCED_FIELDS.has(field);
}

/** Whether validation reported at least one error. */
export function hasErrors(errors: SetupErrors): boolean {
  return FIELD_ORDER.some((field) => errors[field] !== undefined);
}

/** First invalid field in reading order, or undefined when everything is valid. */
export function firstErrorField(errors: SetupErrors): FieldKey | undefined {
  return FIELD_ORDER.find((field) => errors[field] !== undefined);
}

/** Quote each argument separately, including addresses and numeric options. */
export function shellQuote(arg: string): string {
  return `'${arg.replaceAll("'", "'\\''")}'`;
}

/** Trims surrounding blanks and removes a single trailing slash when longer than root. */
export function normalizeDataDir(raw: string): string {
  const trimmed = raw.trim();
  return trimmed.length > 1 && trimmed.endsWith('/') ? trimmed.slice(0, -1) : trimmed;
}

/** Splits comma- or newline-separated network entries, trimming blanks and skipping empties. */
export function parseRefuse(raw: string): string[] {
  return raw
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function hasControlOrHazard(text: string): boolean {
  for (const ch of text) {
    const code = ch.codePointAt(0) ?? 0;
    if (
      code < 0x20 ||
      (code >= 0x7f && code <= 0x9f) ||
      code === 0x061c ||
      code === 0x200e ||
      code === 0x200f ||
      (code >= 0x2028 && code <= 0x202e) ||
      (code >= 0x2066 && code <= 0x2069)
    ) {
      return true;
    }
  }
  return false;
}

function isValidBytesAtLeast(raw: string, minBytes: bigint): boolean {
  const match = SIZE_PATTERN.exec(raw.toLowerCase());
  if (!match) return false;
  const whole = match[1] ?? '0';
  const frac = (match[2] ?? '').padEnd(3, '0');
  const unit = match[3] ?? '';
  const factor = UNIT_BYTES[unit];
  if (factor === undefined) return false;
  const scaled = BigInt(whole) * 1000n + BigInt(frac);
  const product = scaled * factor;
  return product <= MAX_U64 && product >= minBytes * 1000n;
}

function isValidCpus(raw: string): boolean {
  const lower = raw.toLowerCase();
  if (lower === 'all') return true;
  const match = CPUS_PATTERN.exec(lower);
  if (!match) return false;
  const whole = match[1] ?? '0';
  const frac = (match[2] ?? '').padEnd(3, '0');
  const milli = BigInt(whole) * 1000n + BigInt(frac);
  return milli >= MIN_CPUS_MILLI && milli <= MAX_CPUS_MILLI;
}

function isValidJobs(raw: string): boolean {
  if (!JOBS_PATTERN.test(raw)) return false;
  const count = Number(raw);
  return Number.isSafeInteger(count) && count >= 1 && count <= MAX_JOBS;
}

function escapeMountPath(path: string): string {
  return path.slice(1).replaceAll('-', '\\x2d').replaceAll('/', '-');
}

function utf8Length(text: string): number {
  return UTF8_ENCODER.encode(text).length;
}

function isValidDataDir(raw: string): boolean {
  const norm = normalizeDataDir(raw);
  if (norm === DEFAULT_DATA_DIR) return true;
  if (!norm.startsWith('/') || ['/home', '/var', '/opt', '/srv', '/mnt', '/media'].includes(norm))
    return false;
  if (norm.length < 2 || norm.length > MAX_DATA_DIR_LENGTH) return false;
  if (norm.includes('//')) return false;
  if (!DATA_DIR_CHARS.test(norm)) return false;
  const segments = norm.slice(1).split('/');
  for (const segment of segments) {
    if (!segment || segment === '.' || segment === '..') return false;
    if (segment.startsWith('.') || segment.startsWith('-')) return false;
  }
  if (
    escapeMountPath(`${norm}/state`).length + MOUNT_STAGED_SUFFIX_LENGTH >
    MAX_MOUNT_UNIT_LENGTH
  ) {
    return false;
  }
  return !RESERVED_DIRS.some((dir) => norm === dir || norm.startsWith(`${dir}/`));
}

function isValidIpv4(addr: string): boolean {
  const parts = addr.split('.');
  if (parts.length !== 4) return false;
  return parts.every((part) => IPV4_OCTET.test(part) && Number(part) <= 255);
}

function countIpv6Groups(groups: string[], allowIpv4Tail: boolean): number | undefined {
  let total = 0;
  for (let i = 0; i < groups.length; i += 1) {
    const group = groups[i] ?? '';
    const isLast = i === groups.length - 1;
    if (allowIpv4Tail && isLast && group.includes('.')) {
      if (!isValidIpv4(group)) return undefined;
      total += 2;
    } else if (IPV6_GROUP.test(group)) {
      total += 1;
    } else {
      return undefined;
    }
  }
  return total;
}

function isValidIpv6(addr: string): boolean {
  const halves = addr.split('::');
  if (halves.length > 2) return false;
  const hasGap = halves.length === 2;
  const leftRaw = halves[0] ?? '';
  const rightRaw = halves[1] ?? '';
  const left = leftRaw ? leftRaw.split(':') : [];
  const right = hasGap && rightRaw ? rightRaw.split(':') : [];

  const leftCount = countIpv6Groups(left, !hasGap);
  if (leftCount === undefined) return false;
  const rightCount = countIpv6Groups(right, hasGap);
  if (rightCount === undefined) return false;
  const total = leftCount + rightCount;
  return hasGap ? total < 8 : total === 8;
}

function isValidNetwork(entry: string): boolean {
  const parts = entry.split('/');
  if (parts.length > 2) return false;
  const addr = parts[0] ?? '';
  const isV4 = isValidIpv4(addr);
  const isV6 = !isV4 && isValidIpv6(addr);
  if (!isV4 && !isV6) return false;
  if (parts.length === 2) {
    const prefix = parts[1] ?? '';
    if (!DIGITS_ONLY.test(prefix)) return false;
    const maxBits = isV4 ? 32 : 128;
    const bits = Number(prefix);
    if (bits > maxBits) return false;
  }
  return true;
}

function isValidRefuseList(raw: string): boolean {
  return parseRefuse(raw).every(isValidNetwork);
}

function isValidCaFile(raw: string): boolean {
  return raw.length > 0 && !raw.startsWith('-') && !hasControlOrHazard(raw);
}

/** Validates runner setup options for either adding a new runner or updating an existing one. */
export function validateSetup(values: SetupValues, mode: SetupMode): SetupErrors {
  const errors: SetupErrors = {};

  if (values.resources === 'custom') {
    const memory = values.memory.trim();
    if (
      memory &&
      memory.toLowerCase() !== 'all' &&
      !isValidBytesAtLeast(memory, MIN_MEMORY_BYTES)
    ) {
      errors.memory = 'memoryBad';
    }
    const cpus = values.cpus.trim();
    if (cpus && !isValidCpus(cpus)) {
      errors.cpus = 'cpusBad';
    }
  }

  const jobs = values.jobs.trim();
  if (jobs && !isValidJobs(jobs)) {
    errors.jobs = 'jobsBad';
  }

  if (mode === 'add') {
    const dataDir = values.dataDir.trim();
    if (dataDir && !isValidDataDir(dataDir)) {
      errors.dataDir = 'dataDirBad';
    }
    const disk = values.disk.trim();
    if (disk && !isValidBytesAtLeast(disk, MIN_DISK_BYTES)) {
      errors.disk = 'diskBad';
    }
    const name = values.name.trim();
    if (
      name &&
      (name.startsWith('-') || utf8Length(name) > MAX_NAME_LENGTH || hasControlOrHazard(name))
    ) {
      errors.name = 'setupNameBad';
    }
  }

  if (values.refuse.trim() && !isValidRefuseList(values.refuse)) {
    errors.refuse = 'refuseNetworksBad';
  }

  const caFile = values.caFile.trim();
  if (caFile && !isValidCaFile(caFile)) {
    errors.caFile = 'caFileBad';
  }

  return errors;
}

function pushSharedFlags(args: string[], values: SetupValues): void {
  if (values.resources === 'all') {
    args.push('--memory', shellQuote('all'), '--cpus', shellQuote('all'));
  } else if (values.resources === 'custom') {
    const memory = values.memory.trim().toLowerCase();
    if (memory) args.push('--memory', shellQuote(memory));
    const cpus = values.cpus.trim().toLowerCase();
    if (cpus) args.push('--cpus', shellQuote(cpus));
  }

  const jobs = values.jobs.trim();
  if (jobs) args.push('--jobs', shellQuote(jobs));
}

function pushTrailingFlags(args: string[], values: SetupValues): void {
  for (const entry of parseRefuse(values.refuse)) {
    args.push('--refuse', shellQuote(entry));
  }

  const caFile = values.caFile.trim();
  if (caFile) args.push('--ca-file', shellQuote(caFile));

  if (values.yes) args.push('--yes');
}

/** Both forms use the same command. Read a new registration code from the terminal. */
function setupCommand(
  values: SetupValues,
  registration?: { site: URL; local: boolean; hasReleaseKey: boolean; direct: boolean },
): string {
  const args: string[] = [];
  if (registration) {
    const { site, local, hasReleaseKey } = registration;
    const protocol = site.protocol === 'https:' ? " --proto '=https'" : '';
    const proxy = local ? " --noproxy '*'" : '';
    const installer = shellQuote(site.origin + '/api/blood-source/v1/runner/install.sh');
    const source = hasReleaseKey === false ? ' --from-server' : '';
    const ca = values.caFile.trim();
    const trust = ca ? ` --cacert ${shellQuote(ca)}` : '';
    // Download completely before invoking sudo. Leave stdin for both prompts.
    const start = registration.direct
      ? 'sudo ./blood-source runner setup'
      : `(script=$(mktemp) && trap 'rm -f -- "$script"' EXIT && curl -qfsS${protocol}${proxy}${trust} ${installer} -o "$script" && sudo bash "$script" --runner${source}`;
    args.push(`${start} --server ${shellQuote(site.origin)} --code-file -`);
    const name = values.name.trim();
    if (name) args.push('--name', shellQuote(name));
  } else {
    args.push('sudo blood-source runner setup');
  }

  pushSharedFlags(args, values);

  if (registration) {
    const disk = values.disk.trim().toLowerCase();
    if (disk) args.push('--disk', shellQuote(disk));
    const dir = normalizeDataDir(values.dataDir);
    if (dir && dir !== DEFAULT_DATA_DIR) args.push('--data-dir', shellQuote(dir));
  }

  pushTrailingFlags(args, values);
  return args.join(' ') + (registration && !registration.direct ? ')' : '');
}

export function buildAddCommand(
  address: string,
  hasReleaseKey: boolean,
  values: SetupValues,
  direct = false,
): string | undefined {
  let site: URL;
  try {
    site = new URL(address);
  } catch {
    return;
  }
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(site.hostname);
  if (site.protocol !== 'https:' && !(local && site.protocol === 'http:')) return;
  if (!/^[a-zA-Z0-9._:[\]-]+$/.test(site.host) || site.username || site.password) return;
  return setupCommand(values, { site, local, hasReleaseKey, direct });
}

export function buildUpdateCommand(values: SetupValues): string {
  return setupCommand(values);
}
