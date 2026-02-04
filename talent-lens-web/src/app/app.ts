import { Component, OnInit } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { MenuItem } from 'primeng/api';
import { MenubarModule } from 'primeng/menubar';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet,MenubarModule],
  templateUrl: './app.html',
  styleUrl: './app.scss'
})
export class App implements OnInit{
items: MenuItem[] | undefined;

    ngOnInit() {
        /*this.items = [
            {
                label: 'Home',
                icon: 'pi pi-home',
                routerLink: ['/home']
            },
            {
                label: 'About',
                icon: 'pi pi-contact',
                routerLink: ['/about']
            }
        ];*/
    }
  }