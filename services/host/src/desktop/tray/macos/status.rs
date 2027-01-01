use super::super::{emit, icons};
use crate::desktop::tray::{TrayImage, TraySignalKind};
use objc2::rc::Retained;
use objc2::runtime::AnyObject;
use objc2::{
    define_class, msg_send, sel, AllocAnyThread, DefinedClass, MainThreadMarker, MainThreadOnly,
};
use objc2_app_kit::{
    NSBitmapImageRep, NSCellImagePosition, NSColor, NSEventMask, NSFont,
    NSFontAttributeName, NSForegroundColorAttributeName, NSImage, NSLineBreakMode,
    NSMutableParagraphStyle, NSParagraphStyleAttributeName, NSStatusBar,
    NSStatusBarButton, NSStatusItem, NSTextAlignment, NSVariableStatusItemLength,
};
use objc2_foundation::{
    NSAttributedString, NSAttributedStringKey, NSData, NSDictionary, NSObject, NSSize, NSString,
};

const IMAGE_SIZE: f64 = 18.0;
const TITLE_FONT_SIZE: f64 = 8.75;
const TITLE_LINE_HEIGHT: f64 = 9.0;
/// Fixed like v0.8.92 (8 + 18 icon + 6 + 42 title + 8): the item must not
/// grow and shrink as the speed digits change length.
const ITEM_WIDTH_WITH_TITLE: f64 = 82.0;
const ITEM_WIDTH_ICON_ONLY: f64 = 34.0;

pub(super) fn image(spec: &TrayImage) -> Option<Retained<NSImage>> {
    let size = NSSize::new(IMAGE_SIZE, IMAGE_SIZE);
    let image = NSImage::initWithSize(NSImage::alloc(), size);
    let pngs = match spec.template {
        true => icons::template(spec.status),
        false => icons::colored(spec.status),
    };
    for png in pngs {
        let Some(rep) = NSBitmapImageRep::imageRepWithData(&NSData::with_bytes(png)) else {
            continue;
        };
        rep.setSize(size);
        image.addRepresentation(&rep);
    }
    if image.representations().count() == 0 {
        return None;
    }
    image.setTemplate(spec.template);
    Some(image)
}

define_class!(
    #[unsafe(super(NSObject))]
    #[thread_kind = MainThreadOnly]
    #[name = "FlClashTrayClickHandler"]
    struct ClickHandler;

    impl ClickHandler {
        #[unsafe(method(clicked:))]
        fn clicked(&self, _sender: Option<&AnyObject>) {
            emit(TraySignalKind::MenuRequested, 0);
        }
    }
);

impl ClickHandler {
    fn new(mtm: MainThreadMarker) -> Retained<Self> {
        let this = Self::alloc(mtm).set_ivars(());
        unsafe { msg_send![super(this), init] }
    }
}

pub(super) struct StatusItem {
    item: Retained<NSStatusItem>,
    _handler: Retained<ClickHandler>,
    mtm: MainThreadMarker,
}

impl StatusItem {
    pub fn new(mtm: MainThreadMarker) -> Result<Self, String> {
        let bar = NSStatusBar::systemStatusBar();
        let item = bar.statusItemWithLength(NSVariableStatusItemLength);
        let Some(button) = item.button(mtm) else {
            bar.removeStatusItem(&item);
            return Err("the status item came without a button".into());
        };
        // Draw through the button itself, not a custom subview: a subview
        // pinned to the button is laid out below the menu bar on 10.15.
        let handler = ClickHandler::new(mtm);
        button.setImagePosition(NSCellImagePosition::ImageLeft);
        button.setAlignment(NSTextAlignment::Right);
        unsafe {
            button.setTarget(Some(&handler));
            button.setAction(Some(sel!(clicked:)));
        }
        button.sendActionOn(NSEventMask::LeftMouseDown | NSEventMask::RightMouseDown);
        Ok(Self {
            item,
            _handler: handler,
            mtm,
        })
    }

    pub fn item(&self) -> &Retained<NSStatusItem> {
        &self.item
    }

    pub fn set_image(&self, image: &NSImage) {
        if let Some(button) = self.button() {
            button.setImage(Some(image));
        }
    }

    pub fn set_title(&self, title: &str) {
        if let Some(button) = self.button() {
            let attributed = unsafe {
                NSAttributedString::initWithString_attributes(
                    NSAttributedString::alloc(),
                    &NSString::from_str(title),
                    Some(&title_attributes()),
                )
            };
            button.setAttributedTitle(&attributed);
            self.item.setLength(if title.is_empty() {
                ITEM_WIDTH_ICON_ONLY
            } else {
                ITEM_WIDTH_WITH_TITLE
            });
        }
    }

    pub fn remove(self) {
        self.item.setMenu(None);
        NSStatusBar::systemStatusBar().removeStatusItem(&self.item);
    }

    fn button(&self) -> Option<Retained<NSStatusBarButton>> {
        self.item.button(self.mtm)
    }
}

fn title_attributes() -> Retained<NSDictionary<NSAttributedStringKey, AnyObject>> {
    let paragraph = NSMutableParagraphStyle::new();
    paragraph.setMaximumLineHeight(TITLE_LINE_HEIGHT);
    paragraph.setMinimumLineHeight(TITLE_LINE_HEIGHT);
    paragraph.setAlignment(NSTextAlignment::Right);
    paragraph.setLineBreakMode(NSLineBreakMode::ByClipping);
    let font = NSFont::systemFontOfSize(TITLE_FONT_SIZE);
    let color = NSColor::labelColor();
    let keys: [&NSAttributedStringKey; 3] = unsafe {
        [
            NSParagraphStyleAttributeName,
            NSFontAttributeName,
            NSForegroundColorAttributeName,
        ]
    };
    let values: [&AnyObject; 3] = [&paragraph, &font, &color];
    NSDictionary::from_slices(&keys, &values)
}

