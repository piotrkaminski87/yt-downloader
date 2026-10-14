import React, { createContext, useContext, useState, useMemo } from 'react';
import enTranslations from '../locales/en.json';
import plTranslations from '../locales/pl.json';

export type SupportedLanguage = 'en' | 'pl';

const dictionaries: Record<SupportedLanguage, any> = {
  en: enTranslations,
  pl: plTranslations,
};

interface I18nContextValue {
  language: SupportedLanguage;
  setLanguage: (lang: SupportedLanguage) => void;
  t: (key: string, params?: Record<string, string | number>) => string;
}

const I18nContext = createContext<I18nContextValue | undefined>(undefined);

function getNestedTranslation(obj: any, path: string): string | undefined {
  const parts = path.split('.');
  let current = obj;
  for (const part of parts) {
    if (current === undefined || current === null || typeof current !== 'object') {
      return undefined;
    }
    current = current[part];
  }
  return typeof current === 'string' ? current : undefined;
}

export const I18nProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [language, setLanguageState] = useState<SupportedLanguage>(() => {
    if (typeof window !== 'undefined') {
      const saved = localStorage.getItem('yt_app_lang') as SupportedLanguage | null;
      if (saved === 'en' || saved === 'pl') {
        return saved;
      }
      // Check browser/system preference
      const navLang = navigator.language.toLowerCase();
      if (navLang.startsWith('pl')) {
        return 'pl';
      }
    }
    return 'en';
  });

  const setLanguage = (lang: SupportedLanguage) => {
    setLanguageState(lang);
    if (typeof window !== 'undefined') {
      localStorage.setItem('yt_app_lang', lang);
    }
  };

  const t = useMemo(() => {
    return (key: string, params?: Record<string, string | number>): string => {
      const activeDict = dictionaries[language];
      let value = getNestedTranslation(activeDict, key);

      // Fallback to English if missing in current locale
      if (value === undefined && language !== 'en') {
        value = getNestedTranslation(dictionaries.en, key);
      }

      if (value === undefined) {
        return key;
      }

      if (params) {
        return Object.entries(params).reduce((str, [paramKey, paramValue]) => {
          return str.replace(new RegExp(`\\{\\{${paramKey}\\}\\}`, 'g'), String(paramValue));
        }, value);
      }

      return value;
    };
  }, [language]);

  const contextValue = useMemo(
    () => ({
      language,
      setLanguage,
      t,
    }),
    [language, t]
  );

  return <I18nContext.Provider value={contextValue}>{children}</I18nContext.Provider>;
};

export function useTranslation(): I18nContextValue {
  const context = useContext(I18nContext);
  if (!context) {
    throw new Error('useTranslation must be used within an I18nProvider');
  }
  return context;
}
