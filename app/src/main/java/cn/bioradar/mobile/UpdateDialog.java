package cn.bioradar.mobile;

import android.app.Activity;
import android.app.Dialog;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;

/** App-owned presentation for the native download flow. */
final class UpdateDialog {
    private static final int NAVY = 0xff0f3d6e;
    private static final int TEXT = 0xff42566f;
    private static final int SURFACE = 0xffedf3fa;
    private static final int TEAL = 0xff0d9488;
    private static final int MATCH = ViewGroup.LayoutParams.MATCH_PARENT;
    private static final int WRAP = ViewGroup.LayoutParams.WRAP_CONTENT;

    private final Activity activity;

    UpdateDialog(Activity activity) { this.activity = activity; }

    Dialog show(String title, View body, String secondary, Runnable onCancel, String primary, Runnable onConfirm) {
        Dialog dialog = new Dialog(activity);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setCanceledOnTouchOutside(false);
        dialog.setOnCancelListener(ignored -> run(onCancel));

        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(rounded(Color.WHITE, 20));
        card.setPadding(dp(22), dp(20), dp(22), dp(18));
        card.setAccessibilityPaneTitle(title);
        card.addView(text("应用更新", 12, TEAL, true));
        TextView heading = text(title, 22, NAVY, true);
        heading.setAccessibilityHeading(true);
        heading.setPadding(0, dp(5), 0, dp(12));
        card.addView(heading);

        int width = Math.min(dp(420), activity.getResources().getDisplayMetrics().widthPixels - dp(32));
        int maxBodyHeight = Math.max(dp(72), activity.getResources().getDisplayMetrics().heightPixels - dp(235));
        ScrollView content = new ScrollView(activity) {
            @Override protected void onMeasure(int widthSpec, int heightSpec) {
                int limit = MeasureSpec.getMode(heightSpec) == MeasureSpec.UNSPECIFIED ? maxBodyHeight
                    : Math.min(maxBodyHeight, MeasureSpec.getSize(heightSpec));
                super.onMeasure(widthSpec, MeasureSpec.makeMeasureSpec(limit, MeasureSpec.AT_MOST));
            }
        };
        content.addView(body, new ViewGroup.LayoutParams(MATCH, WRAP));
        card.addView(content, new LinearLayout.LayoutParams(MATCH, WRAP));

        LinearLayout actions = new LinearLayout(activity);
        actions.setPadding(0, dp(18), 0, 0);
        if (secondary != null) {
            addAction(actions, secondary, primary == null, dialog, onCancel, false);
        }
        if (primary != null) {
            addAction(actions, primary, true, dialog, onConfirm, secondary != null);
        }
        card.addView(actions, new LinearLayout.LayoutParams(MATCH, WRAP));
        dialog.setContentView(card);
        Window window = dialog.getWindow();
        if (window != null) window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        dialog.show();
        if (window != null) window.setLayout(width, WRAP);
        return dialog;
    }

    TextView description(String value) {
        TextView description = text(value, 14, TEXT, false);
        description.setLineSpacing(dp(4), 1f);
        return description;
    }

    LinearLayout progressBody(TextView label, ProgressBar progress) {
        LinearLayout content = new LinearLayout(activity);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setBackground(rounded(SURFACE, 12));
        content.setPadding(dp(14), dp(12), dp(14), dp(12));
        content.addView(label);
        progress.setProgressTintList(ColorStateList.valueOf(TEAL));
        progress.setProgressBackgroundTintList(ColorStateList.valueOf(0xffcad9e9));
        LinearLayout.LayoutParams bar = new LinearLayout.LayoutParams(MATCH, dp(12));
        bar.topMargin = dp(8);
        content.addView(progress, bar);
        return content;
    }

    private void addAction(LinearLayout row, String label, boolean primary, Dialog dialog, Runnable action, boolean spaced) {
        Button button = new Button(activity);
        button.setText(label);
        button.setAllCaps(false);
        button.setTextSize(14);
        button.setTextColor(primary ? Color.WHITE : NAVY);
        button.setStateListAnimator(null);
        button.setMinHeight(dp(48));
        button.setPadding(dp(6), dp(6), dp(6), dp(6));
        int feedback = primary ? 0x36ffffff : 0x20163f6a;
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(feedback), rounded(primary ? NAVY : SURFACE, 10), null));
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(0, WRAP, 1);
        if (spaced) size.setMarginStart(dp(10));
        row.addView(button, size);
        button.setOnClickListener(ignored -> { dialog.dismiss(); run(action); });
    }

    private TextView text(String value, int size, int color, boolean bold) {
        TextView text = new TextView(activity);
        text.setText(value);
        text.setTextSize(size);
        text.setTextColor(color);
        if (bold) text.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return text;
    }

    private GradientDrawable rounded(int color, int radius) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(color);
        background.setCornerRadius(dp(radius));
        return background;
    }

    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
    private static void run(Runnable action) { if (action != null) action.run(); }
}
