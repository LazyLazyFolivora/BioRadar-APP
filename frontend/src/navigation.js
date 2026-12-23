import { defineStore } from 'pinia';

export const radarBoards = [
  ['class-1', '1类新药'], ['class-2', '2类新药'], ['fda-cder', 'FDA CDER'], ['compound', '复方药物']
];

export const useNavigation = defineStore('navigation', {
  state: () => ({
    page: 'daily', active: '', label: '', board: '', menu: '',
    account: '', status: '', exitLabel: '', canAsk: false
  })
});
