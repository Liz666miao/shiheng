export default defineAppConfig({
  pages: [
    'pages/login/index',
    'pages/index/index',
    'pages/chat/index',
    'pages/diary/index',
    'pages/mine/index',
    'pages/recipe/index',
    'pages/profile/index',
    'pages/pantry/index',
    'pages/analyze/index',
    'pages/plan/index',
    'pages/favorites/index',
    'pages/settings/index'
  ],
  window: {
    backgroundTextStyle: 'light',
    navigationBarBackgroundColor: '#fff',
    navigationBarTitleText: '食衡',
    navigationBarTextStyle: 'black'
  },
  tabBar: {
    color: '#8b9289',
    selectedColor: '#187a4b',
    backgroundColor: '#ffffff',
    borderStyle: 'white',
    list: [
      {
        pagePath: 'pages/index/index',
        text: '推荐',
        iconPath: 'assets/tab/home.png',
        selectedIconPath: 'assets/tab/home-on.png'
      },
      {
        pagePath: 'pages/chat/index',
        text: 'AI 选菜',
        iconPath: 'assets/tab/chat.png',
        selectedIconPath: 'assets/tab/chat-on.png'
      },
      {
        pagePath: 'pages/diary/index',
        text: '餐盘',
        iconPath: 'assets/tab/diary.png',
        selectedIconPath: 'assets/tab/diary-on.png'
      },
      {
        pagePath: 'pages/mine/index',
        text: '我的',
        iconPath: 'assets/tab/mine.png',
        selectedIconPath: 'assets/tab/mine-on.png'
      }
    ]
  }
})
