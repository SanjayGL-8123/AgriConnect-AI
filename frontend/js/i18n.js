// 22 Scheduled Indian Languages + English UI dictionary (Default: Kannada 'kn')

export const LANGUAGES = [
  ['kn', 'ಕನ್ನಡ (Kannada)'],
  ['en', 'English'],
  ['hi', 'हिन्दी (Hindi)'],
  ['ta', 'தமிழ் (Tamil)'],
  ['te', 'తెలుగు (Telugu)'],
  ['ml', 'മലയാളം (Malayalam)'],
  ['mr', 'मराठी (Marathi)'],
  ['gu', 'ગુજરાતી (Gujarati)'],
  ['bn', 'বাংলা (Bengali)'],
  ['pa', 'ਪੰਜਾਬੀ (Punjabi)'],
  ['or', 'ଓଡ଼ିଆ (Odia)'],
  ['as', 'অসমীয়া (Assamese)'],
  ['ur', 'اردو (Urdu)'],
  ['kok', 'कोंकणी (Konkani)'],
  ['ks', 'कॉशुर (Kashmiri)'],
  ['mai', 'मैथिली (Maithili)'],
  ['mni', 'ꯃꯩꯇꯩꯂꯣꯟ (Manipuri)'],
  ['ne', 'नेपाली (Nepali)'],
  ['sa', 'संस्कृतम् (Sanskrit)'],
  ['sd', 'سنڌي (Sindhi)'],
  ['doi', 'डोगरी (Dogri)'],
  ['brx', 'बड़ो (Bodo)'],
  ['sat', 'ᱥᱟᱱᱛᱟᱲᱤ (Santali)'],
];

export const BCP47_MAP = {
  kn: 'kn-IN', en: 'en-IN', hi: 'hi-IN', ta: 'ta-IN', te: 'te-IN',
  ml: 'ml-IN', mr: 'mr-IN', gu: 'gu-IN', bn: 'bn-IN', pa: 'pa-IN',
  or: 'or-IN', as: 'as-IN', ur: 'ur-IN', kok: 'kok-IN', ks: 'ks-IN',
  mai: 'mai-IN', mni: 'mni-IN', ne: 'ne-IN', sa: 'sa-IN', sd: 'sd-IN',
  doi: 'doi-IN', brx: 'brx-IN', sat: 'sat-IN',
};

const DICT = {
  en: {
    brand: 'AgriConnect AI',
    tagline: 'Direct Farmer-to-Market Live Bidding & Intelligence',
    navFarmer: 'Farmer Hub',
    navMarket: 'Marketplace & Bidding',
    navInsights: 'AI Market Intelligence',
    navAssistant: 'AI & Voice Assistant',
    navRewards: 'Rewards & Equipment',
    navWallet: 'Buyer Wallet',
    navAdmin: 'Admin Console',
    loginTitle: 'Sign In or Register Free',
    logout: 'Logout',
    addCrop: 'Add Crop Listing',
  },
  kn: {
    brand: 'ಅಗ್ರಿಕನೆಕ್ಟ್ AI',
    tagline: 'ರೈತರಿಂದ ನೇರ ಮಾರುಕಟ್ಟೆ ಮತ್ತು ಲೈವ್ ಬಿಡ್ಡಿಂಗ್ ವೇದಿಕೆ',
    navFarmer: 'ರೈತ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್',
    navMarket: 'ಮಾರುಕಟ್ಟೆ ಮತ್ತು ಬಿಡ್ಡಿಂಗ್',
    navInsights: 'AI ಮಾರುಕಟ್ಟೆ ವಿಶ್ಲೇಷಣೆ',
    navAssistant: 'AI ಮತ್ತು ಧ್ವನಿ ಸಹಾಯಕ',
    navRewards: 'ರಿವಾರ್ಡ್ಸ್ ಮತ್ತು ಉಪಕರಣಗಳು',
    navWallet: 'ಖರೀದಿದಾರ ವಾಲೆಟ್',
    navAdmin: 'ನಿರ್ವಾಹಕ ಫಲಕ',
    loginTitle: 'ಲಾಗಿನ್ ಅಥವಾ ಉಚಿತ ನೋಂದಣಿ',
    logout: 'ಲಾಗ್ ಔಟ್',
    addCrop: 'ಬೆಳೆ ಪಟ್ಟಿ ಸೇರಿಸಿ',
  },
  hi: {
    brand: 'एग्रीकनेक्ट AI',
    tagline: 'किसानों से सीधा बाज़ार और लाइव बोली मंच',
    navFarmer: 'किसान डैशबोर्ड',
    navMarket: 'बाज़ार और लाइव बोली',
    navInsights: 'AI बाज़ार विश्लेषण',
    navAssistant: 'AI और वॉयस सहायक',
    navRewards: 'रिवॉर्ड्स और उपकरण',
    navWallet: 'खरीदार वॉलेट',
    navAdmin: 'एडमिन पैनल',
    loginTitle: 'लॉगिन या मुफ्त पंजीकरण',
    logout: 'लॉग आउट',
    addCrop: 'फसल सूची जोड़ें',
  },
};

export function tr(lang, key) {
  return (DICT[lang] && DICT[lang][key]) || DICT.en[key] || key;
}
