import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App as AntApp, ConfigProvider } from 'antd'
import App from './App'
import './index.css'

const theme = {
  token: {
    fontFamily: "'IBM Plex Sans', 'Helvetica Neue', sans-serif",
    colorPrimary: '#1f5c4a',
    colorText: '#1b1f1d',
    colorTextSecondary: '#74786f',
    colorBorder: '#d6d1c4',
    colorBorderSecondary: '#e1ddd2',
    colorBgLayout: '#f4f2ec',
    colorBgContainer: '#fffefb',
    colorError: '#9b2c2c',
    colorWarning: '#a2650f',
    borderRadius: 3,
    fontSize: 14,
  },
  components: {
    Table: { headerBg: 'transparent', rowHoverBg: '#f6f4ee', cellPaddingBlockMD: 10 },
    Button: { primaryShadow: 'none', defaultShadow: 'none' },
  },
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ConfigProvider theme={theme}>
      <AntApp>
        <App />
      </AntApp>
    </ConfigProvider>
  </StrictMode>,
)
