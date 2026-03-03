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
export class App {
items: MenuItem[] | undefined;

}