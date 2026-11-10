import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App as AntApp, ConfigProvider } from 'antd'
import App from './App'
import './index.css'

const theme = {
  token: {
    fontFamily: "'IBM Plex Sans', 'Helvetica Neue', sans-serif",
    colorPrimary: '#C96442',
    colorPrimaryHover: '#B5573A',
    colorPrimaryActive: '#A84E33',
    colorLink: '#C96442',
    colorText: '#141413',
    colorTextSecondary: '#6B6A65',
    colorBorder: '#DEDCD1',
    colorBorderSecondary: '#E8E6DC',
    colorBgLayout: '#FAF9F5',
    colorBgContainer: '#FFFFFF',
    colorSuccess: '#4F7A4A',
    colorWarning: '#A8741A',
    colorError: '#B04A3A',
    borderRadius: 8,
    borderRadiusLG: 12,
    fontSize: 14,
    controlHeight: 34,
    boxShadow: 'none',
    boxShadowSecondary: '0 4px 16px rgba(20, 20, 19, 0.06)',
  },
  components: {
    Table: { headerBg: 'transparent', rowHoverBg: '#F5F3EC', cellPaddingBlockMD: 13, cellPaddingInlineMD: 16 },
    Button: { primaryShadow: 'none', defaultShadow: 'none', dangerShadow: 'none', fontWeight: 500 },
    Select: { optionSelectedBg: '#F3EEE6' },
    Segmented: { itemSelectedBg: '#FFFFFF', trackBg: '#F0EEE6' },
    Drawer: { colorBgElevated: '#FAF9F5' },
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
