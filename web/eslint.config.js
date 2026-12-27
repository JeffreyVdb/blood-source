import solid from 'eslint-plugin-solid/configs/v2';
import tseslint from 'typescript-eslint';

export default tseslint.config({ ignores: ['dist'] }, tseslint.configs.recommended, {
  files: ['**/*.{ts,tsx}'],
  ...solid,
});
