import { Routes } from '@angular/router';
import { Home } from './core/components/home/home';
import { About } from './core/components/about/about';

export const routes: Routes = [             
  { path: 'home', component: Home },
  { path: 'about', component: About },
  { path: '', redirectTo: '/home', pathMatch: 'full' }
];
