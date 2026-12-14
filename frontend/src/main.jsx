import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App.jsx';
import ServiceNotice from './components/ServiceNotice.jsx';
import { AppProvider } from './context/AppContext.jsx';
import './styles/theme.css';
import './styles/global.css';
import './styles/landing.css';
import './styles/sidebar.css';
import './styles/pages.css';
import './styles/responsive.css';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <ServiceNotice>
        <AppProvider>
          <App />
        </AppProvider>
      </ServiceNotice>
    </BrowserRouter>
  </React.StrictMode>
);
