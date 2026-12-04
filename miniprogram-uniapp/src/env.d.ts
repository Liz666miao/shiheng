/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<{}, {}, any>
  export default component
}

// uni-app 编译期注入的平台常量，避免为了 process.env 引入整套 Node 类型。
declare const process: {
  env: {
    UNI_PLATFORM?: string
    NODE_ENV?: string
  }
}
