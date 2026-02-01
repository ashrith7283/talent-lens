import { Injectable } from '@angular/core';
import { initializeApp } from 'firebase/app';
import { getFirestore } from 'firebase/firestore';

@Injectable({
  providedIn: 'root',
})
export class Firebase {
  db: any;

  constructor() {
    const firebaseConfig = {
      apiKey: 'AIzaSyDdnWq0Z0ffI0N2A3i9o7_HLiGwmkm5Nk8',
      authDomain: 'talent-lens-c10af.firebaseapp.com',
      projectId: 'talent-lens-c10af',
      storageBucket: 'talent-lens-c10af.firebasestorage.app',
      messagingSenderId: '446963845313',
      appId: '1:446963845313:web:c964573b1884038efb2c40',
      measurementId: 'G-8HQS3ZSB19',
    };

    const app = initializeApp(firebaseConfig);
    this.db = getFirestore(app);
  }
}
