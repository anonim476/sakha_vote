// Справочник округов для новостей и плиток главной (тот же список, что в backend/fixtures/data_Yakutsk.json).
// Идеи и опросы приходят из API.
window.MOCK_DATA = {
  districts: [
    {
      title: 'district.cities',
      items: [
        { id: 'avtodorozhny', name: 'Автодорожный округ' },
        { id: 'gagarinsky', name: 'Гагаринский округ' },
        { id: 'gubinsky', name: 'Губинский округ' },
        { id: 'oktyabrsky', name: 'Октябрьский округ' },
        { id: 'promyshlenny', name: 'Промышленный округ' },
        { id: 'saisarsky', name: 'Сайсарский округ' },
        { id: 'stroitelny', name: 'Строительный округ' },
        { id: 'tsentralny', name: 'Центральный округ' }
      ]
    },
    {
      title: 'district.micro',
      items: [
        { id: 'kangalassy', name: 'Микрорайон Кангалассы' },
        { id: 'markha', name: 'Микрорайон Марха' }
      ]
    },
    {
      title: 'district.villages',
      items: [
        { id: 'magan', name: 'Село Маган' },
        { id: 'prigorodny', name: 'Село Пригородный' },
        { id: 'tabaga', name: 'Село Табага' }
      ]
    },
    {
      title: 'district.nasleg',
      items: [
        { id: 'tulagino-kildyamsky', name: 'Тулагино-Кильдямский наслег' },
        { id: 'khatassky', name: 'Хатасский наслег' }
      ]
    }
  ]
};
