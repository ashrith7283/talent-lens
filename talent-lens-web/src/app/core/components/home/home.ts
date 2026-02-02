import { Component, OnInit } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { Core } from '../../services/core';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-home',
  standalone:true,
  imports: [ButtonModule, CommonModule],
  templateUrl: './home.html',
  styleUrls: ['./home.scss'],
})
export class Home implements OnInit {
  sample: string | undefined;

  constructor(private core: Core) {}

  ngOnInit() {}

  fetchSample() {
    this.core.getSample().subscribe((res) => {
      this.sample = res.sample;
    });
  }
}
