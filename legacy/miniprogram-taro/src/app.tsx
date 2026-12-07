import { useEffect } from 'react';
import Taro, { useDidShow, useDidHide } from '@tarojs/taro';
import { AUTH_REQUIRED, AuthRequiredPayload } from './services/auth';
import { goLogin } from './utils/nav';
// 全局样式
import './app.scss';

function App(props: { children: React.ReactNode }) {
  useEffect(() => {
    const onAuthRequired = (payload?: AuthRequiredPayload) => {
      goLogin(payload?.returnTo, payload?.reason);
    };
    Taro.eventCenter.on(AUTH_REQUIRED, onAuthRequired);
    return () => { Taro.eventCenter.off(AUTH_REQUIRED, onAuthRequired); };
  }, []);

  // 对应 onShow
  useDidShow(() => {});

  // 对应 onHide
  useDidHide(() => {});

  return props.children;
}

export default App;
