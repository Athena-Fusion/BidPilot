/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#EDF3FC',
          100: '#DCE8FA',
          200: '#C7DAF5',
          500: '#2B61B3',
          600: '#1E4B8F',
          700: '#1E4B8F',
          800: '#163A70',
          900: '#102B54',
        },
        primary: {
          50: '#EDF3FC',
          100: '#DCE8FA',
          200: '#C7DAF5',
          300: '#9EC0ED',
          400: '#5D8FD6',
          500: '#2B61B3',
          600: '#1E4B8F',
          700: '#1E4B8F',
          800: '#163A70',
          900: '#102B54',
        },
      },
    },
  },
  plugins: [],
}
