import type { UserConfigExport } from '@tarojs/cli';
export default {
  logger: {
    quiet: false,
    stats: true,
  },
  mini: {},
  h5: {
    output: {
      filename: 'js/[name].js',
      chunkFilename: 'js/[name].js',
    },
    devServer: {
      open: false,
      headers: { 'Cache-Control': 'no-store' },
    },
  },
} satisfies UserConfigExport<'webpack5'>;
