// The iPhone widget can only read pictures from the folder it shares with the app, so they are copied there once.
import { Asset } from 'expo-asset';
import { File } from 'expo-file-system';
import { widgetsDirectory } from 'expo-widgets';

const VERSION = 'v1-'; // change when the pictures change (tools/widget_art.py)
const ART: Record<string, number> = {
  w_add: require('../../assets/widget/w_add.png'),
  w_arc0: require('../../assets/widget/w_arc0.png'),
  w_arc1: require('../../assets/widget/w_arc1.png'),
  w_arc10: require('../../assets/widget/w_arc10.png'),
  w_arc11: require('../../assets/widget/w_arc11.png'),
  w_arc12: require('../../assets/widget/w_arc12.png'),
  w_arc2: require('../../assets/widget/w_arc2.png'),
  w_arc3: require('../../assets/widget/w_arc3.png'),
  w_arc4: require('../../assets/widget/w_arc4.png'),
  w_arc5: require('../../assets/widget/w_arc5.png'),
  w_arc6: require('../../assets/widget/w_arc6.png'),
  w_arc7: require('../../assets/widget/w_arc7.png'),
  w_arc8: require('../../assets/widget/w_arc8.png'),
  w_arc9: require('../../assets/widget/w_arc9.png'),
  w_bg: require('../../assets/widget/w_bg.png'),
  w_bgs: require('../../assets/widget/w_bgs.png'),
  w_clear: require('../../assets/widget/w_clear.png'),
  w_day0: require('../../assets/widget/w_day0.png'),
  w_day1: require('../../assets/widget/w_day1.png'),
  w_day2: require('../../assets/widget/w_day2.png'),
  w_day3: require('../../assets/widget/w_day3.png'),
  w_day4: require('../../assets/widget/w_day4.png'),
  w_day5: require('../../assets/widget/w_day5.png'),
  w_day6: require('../../assets/widget/w_day6.png'),
  w_dial: require('../../assets/widget/w_dial.png'),
  w_done: require('../../assets/widget/w_done.png'),
  w_gem: require('../../assets/widget/w_gem.png'),
  w_gemg: require('../../assets/widget/w_gemg.png'),
  w_n1: require('../../assets/widget/w_n1.png'),
  w_n10: require('../../assets/widget/w_n10.png'),
  w_n11: require('../../assets/widget/w_n11.png'),
  w_n12: require('../../assets/widget/w_n12.png'),
  w_n13: require('../../assets/widget/w_n13.png'),
  w_n14: require('../../assets/widget/w_n14.png'),
  w_n15: require('../../assets/widget/w_n15.png'),
  w_n16: require('../../assets/widget/w_n16.png'),
  w_n17: require('../../assets/widget/w_n17.png'),
  w_n18: require('../../assets/widget/w_n18.png'),
  w_n19: require('../../assets/widget/w_n19.png'),
  w_n2: require('../../assets/widget/w_n2.png'),
  w_n20: require('../../assets/widget/w_n20.png'),
  w_n21: require('../../assets/widget/w_n21.png'),
  w_n22: require('../../assets/widget/w_n22.png'),
  w_n23: require('../../assets/widget/w_n23.png'),
  w_n24: require('../../assets/widget/w_n24.png'),
  w_n25: require('../../assets/widget/w_n25.png'),
  w_n26: require('../../assets/widget/w_n26.png'),
  w_n27: require('../../assets/widget/w_n27.png'),
  w_n28: require('../../assets/widget/w_n28.png'),
  w_n29: require('../../assets/widget/w_n29.png'),
  w_n3: require('../../assets/widget/w_n3.png'),
  w_n30: require('../../assets/widget/w_n30.png'),
  w_n31: require('../../assets/widget/w_n31.png'),
  w_n4: require('../../assets/widget/w_n4.png'),
  w_n5: require('../../assets/widget/w_n5.png'),
  w_n6: require('../../assets/widget/w_n6.png'),
  w_n7: require('../../assets/widget/w_n7.png'),
  w_n8: require('../../assets/widget/w_n8.png'),
  w_n9: require('../../assets/widget/w_n9.png'),
  w_off: require('../../assets/widget/w_off.png'),
  w_on: require('../../assets/widget/w_on.png'),
  w_rule: require('../../assets/widget/w_rule.png'),
};

let ready: Promise<string> | null = null;

/** Where the widget finds its pictures: add a name and ".png". Empty when they couldn't be copied. */
export function artPath(): Promise<string> {
  return (ready ||= copy().catch(() => {
    ready = null; // try again on the next update
    return '';
  }));
}

async function copy(): Promise<string> {
  if (!widgetsDirectory) return '';
  const base = widgetsDirectory.replace(/\/?$/, '/') + VERSION;
  await Promise.all(Object.entries(ART).map(async ([name, module]) => {
    const to = new File(`${base}${name}.png`);
    if (to.exists) return;
    const { localUri } = await Asset.fromModule(module).downloadAsync();
    if (!localUri) throw new Error(`no picture: ${name}`);
    await new File(localUri).copy(to);
  }));
  return base;
}
