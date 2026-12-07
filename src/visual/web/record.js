(function () {
  const RECORD = {
    botTime: '0m 22s 680ms',
    oldTime: '0m 24s 435ms',
    margin: '-1.755s',
    apples: '25',
    caption: 'Standard Puddling Mod shows when 25 apples hit (under 25 @ top-middle of screen)',
    video: '/assets/wr_run.mp4',
  };

  const $ = id => document.getElementById(id);
  $('bot-time').textContent = RECORD.botTime;
  $('old-time').textContent = RECORD.oldTime;
  $('margin').textContent = RECORD.margin;
  $('apples').textContent = RECORD.apples;
  $('caption').textContent = RECORD.caption;

  const v = document.createElement('video');
  v.src = RECORD.video;
  v.controls = true;
  v.playsInline = true;
  v.preload = 'metadata';
  v.addEventListener('loadedmetadata', () => {
    $('placeholder').style.display = 'none';
  });
  v.addEventListener('error', () => {
    v.remove();
    $('placeholder').style.display = '';
  });
  $('screen').appendChild(v);

  $('strip').addEventListener('error', () => {
    $('strip').style.display = 'none';
    $('strip-missing').style.display = 'block';
  });
})();
