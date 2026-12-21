// Copies assets/widget into Android's drawables, where the home screen widget looks for its pictures.
const { withDangerousMod } = require('expo/config-plugins');
const fs = require('fs');
const path = require('path');

module.exports = (config) =>
  withDangerousMod(config, ['android', (c) => {
    const from = path.join(c.modRequest.projectRoot, 'assets', 'widget');
    const res = path.join(c.modRequest.platformProjectRoot, 'app', 'src', 'main', 'res');
    for (const name of fs.readdirSync(from)) {
      if (!name.endsWith('.png') || name === 'w_bgs.png') continue; // the square one is for iPhone
      // the stretching frame keeps its thickness on every screen; the rest are sized by the widget
      const to = path.join(res, name.endsWith('.9.png') ? 'drawable-xxhdpi' : 'drawable-nodpi');
      fs.mkdirSync(to, { recursive: true });
      fs.copyFileSync(path.join(from, name), path.join(to, name));
    }
    return c;
  }]);
