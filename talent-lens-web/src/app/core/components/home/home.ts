import { Component, OnInit } from '@angular/core';
import { ButtonModule } from 'primeng/button';

@Component({
  selector: 'app-home',
  standalone:true,
  imports: [ButtonModule],
  templateUrl: './home.html',
  styleUrls: ['./home.scss'],
})
export class Home {
}
